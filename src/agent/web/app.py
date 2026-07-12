"""PCB web console: prompts, jobs, questions."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from agent import db
from agent.prompts import default_body, get, list_prompt_meta, reset, save
from agent.prompts.defaults import PROMPT_DEFAULTS
from agent.ui import spawn_worker
from agent.web import auth
from agent.web.csv_jobs import delimiter_char, parse_jobs_csv
from agent.web.question_actions import _question_payload, regenerate_question

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("PCB_DB", "data/pcb.db"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.ensure_db(DB_PATH)
    yield


app = FastAPI(title="PCB Describer Console", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=auth.session_secret(),
    session_cookie="pcb_session",
    same_site="lax",
    https_only=False,
)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def _fmt_ts(ts: float | None) -> str:
    if not ts:
        return "—"
    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().strftime(
        "%Y-%m-%d %H:%M"
    )


templates.env.filters["ts"] = _fmt_ts


def _db() -> Path:
    db.ensure_db(DB_PATH)
    return DB_PATH


def _ctx(request: Request, **extra):
    return {
        "request": request,
        "authed": auth.is_authenticated(request),
        "web_password_set": bool(auth.web_password()),
        **extra,
    }


# --- auth ---


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if auth.is_authenticated(request):
        return RedirectResponse("/", status_code=303)
    err = None
    if not auth.web_password():
        err = "Set WEB_PASSWORD in .env"
    return templates.TemplateResponse(request, "login.html", _ctx(request, error=err),
    )


@app.post("/login")
async def login_submit(request: Request, password: str = Form("")):
    if auth.try_login(password):
        request.session[auth.SESSION_KEY] = True
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(request, "login.html", _ctx(request, error="Incorrect password"),
        status_code=401,
    )


@app.post("/logout")
def logout(request: Request):
    return auth.logout(request)


# --- jobs ---


@app.get("/", response_class=HTMLResponse)
def jobs_list(request: Request):
    if not auth.is_authenticated(request):
        return RedirectResponse("/login", status_code=303)
    jobs = db.list_jobs(path=_db(), limit=100)
    pending_n = len(db.list_pending_questions(path=_db()))
    return templates.TemplateResponse(request, "jobs.html", _ctx(request, jobs=jobs, pending_n=pending_n),
    )


@app.get("/jobs/new", response_class=HTMLResponse)
def job_new(request: Request, preset: int | None = None):
    if not auth.is_authenticated(request):
        return RedirectResponse("/login", status_code=303)
    hints = db.get_last_hints(path=_db())
    if preset is not None:
        p = db.get_hint_preset(preset, path=_db())
        if p:
            hints = {
                "project_hint": p["project_hint"],
                "task_hint": p["task_hint"],
                "device_hint": p["device_hint"],
                "object_hint": p["object_hint"],
            }
    presets = db.list_hint_presets(path=_db(), limit=15)
    return templates.TemplateResponse(
        request,
        "job_new.html",
        _ctx(
            request,
            hints=hints,
            presets=presets,
            output_lang="en",
            error=None,
            csv_ok=None,
            csv_errors=None,
            csv_text="",
            csv_delimiter="comma",
        ),
    )


@app.post("/jobs/new")
async def job_create(
    request: Request,
    part_numbers: str = Form(""),
    project: str = Form(""),
    task: str = Form(""),
    device: str = Form(""),
    object_hint: str = Form(""),
    output_lang: str = Form("en"),
    hitl: str | None = Form(None),
):
    if not auth.is_authenticated(request):
        return RedirectResponse("/login", status_code=303)
    parts = [p.strip() for p in part_numbers.replace(",", " ").split() if p.strip()]
    if not parts:
        presets = db.list_hint_presets(path=_db(), limit=15)
        return templates.TemplateResponse(request, "job_new.html", _ctx(
                request,
                hints={
                    "project_hint": project,
                    "task_hint": task,
                    "device_hint": device,
                    "object_hint": object_hint,
                },
                presets=presets,
                output_lang=output_lang or "en",
                error="Provide at least one part number",
                csv_ok=None,
                csv_errors=None,
                csv_text="",
                csv_delimiter="comma",
            ),
            status_code=400,
        )
    job = db.create_job(
        parts,
        project_hint=project.strip(),
        task_hint=task.strip(),
        device_hint=device.strip(),
        object_hint=object_hint.strip(),
        output_lang=output_lang,
        auto=not bool(hitl),
        path=_db(),
    )
    spawn_worker(_db())
    return RedirectResponse(f"/jobs/{job.id}", status_code=303)


@app.post("/jobs/new/csv")
async def job_create_csv(
    request: Request,
    csv_text: str = Form(""),
    delimiter: str = Form("comma"),
    output_lang: str = Form("en"),
):
    if not auth.is_authenticated(request):
        return RedirectResponse("/login", status_code=303)
    hints = db.get_last_hints(path=_db())
    presets = db.list_hint_presets(path=_db(), limit=15)
    delim = delimiter_char(delimiter)
    rows, errors = parse_jobs_csv(csv_text, delimiter=delim)
    if not rows:
        return templates.TemplateResponse(
            request,
            "job_new.html",
            _ctx(
                request,
                hints=hints,
                presets=presets,
                output_lang=output_lang or "en",
                error=None,
                csv_ok=None,
                csv_errors=errors or ["No valid rows"],
                csv_text=csv_text,
                csv_delimiter=delimiter or "comma",
            ),
            status_code=400,
        )

    created_ids: list[str] = []
    for row in rows:
        job = db.create_job(
            row.part_numbers,
            project_hint=row.project,
            task_hint=row.task,
            device_hint=row.device,
            object_hint=row.controlled_object,
            output_lang=output_lang,
            auto=not row.hitl,
            path=_db(),
        )
        created_ids.append(job.id)

    spawn_worker(_db())
    if len(created_ids) == 1:
        return RedirectResponse(f"/jobs/{created_ids[0]}", status_code=303)

    msg = f"Created {len(created_ids)} jobs."
    if errors:
        msg += f" Skipped {len(errors)} row(s)."
    return templates.TemplateResponse(
        request,
        "job_new.html",
        _ctx(
            request,
            hints=hints,
            presets=presets,
            output_lang=output_lang or "en",
            error=None,
            csv_ok=msg,
            csv_errors=errors or None,
            csv_text="",
            csv_delimiter=delimiter or "comma",
        ),
    )


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_detail(request: Request, job_id: str):
    if not auth.is_authenticated(request):
        return RedirectResponse("/login", status_code=303)
    job = db.get_job(job_id, path=_db())
    if job is None:
        return HTMLResponse("Job not found", status_code=404)
    prev_job_id, next_job_id = db.get_adjacent_job_ids(job_id, path=_db())
    artifacts = db.list_artifacts(job_id, path=_db())
    questions = db.questions_for_job(job_id, path=_db())
    hitl_items = [_question_payload(q, job) for q in questions]
    # pretty payloads
    art_view = []
    for a in artifacts:
        payload = a["payload"]
        if isinstance(payload, (dict, list)):
            pretty = json.dumps(payload, ensure_ascii=False, indent=2)
        else:
            pretty = str(payload)
        art_view.append({**a, "pretty": pretty})
    report = db.get_artifact(job_id, "report", path=_db())
    article = db.get_artifact(job_id, "article", path=_db())
    article_text = ""
    if isinstance(article, dict):
        article_text = article.get("full_text") or ""
    return templates.TemplateResponse(request, "job_detail.html", _ctx(
            request,
            job=job,
            prev_job_id=prev_job_id,
            next_job_id=next_job_id,
            artifacts=art_view,
            questions=questions,
            hitl_items=hitl_items,
            report=report if isinstance(report, str) else (report or ""),
            article_text=article_text,
        ),
    )


# --- questions ---


@app.get("/questions", response_class=HTMLResponse)
def questions_page(request: Request):
    if not auth.is_authenticated(request):
        return RedirectResponse("/login", status_code=303)
    pending = db.list_pending_questions(path=_db())
    enriched = []
    for q in pending:
        job = db.get_job(q.job_id, path=_db())
        if job is None:
            continue
        enriched.append(_question_payload(q, job))
    return templates.TemplateResponse(
        request, "questions.html", _ctx(request, items=enriched)
    )


@app.post("/questions/{question_id}/answer")
async def question_answer(
    request: Request,
    question_id: str,
    index: str | None = Form(None),
    text: str | None = Form(None),
):
    if not auth.is_authenticated(request):
        return RedirectResponse("/login", status_code=303)
    idx = int(index) if index and str(index).isdigit() else None
    custom = (text or "").strip() or None
    if custom:
        db.answer_question(question_id, text=custom, path=_db())
    elif idx is not None:
        db.answer_question(question_id, index=idx, path=_db())
    else:
        return RedirectResponse("/questions", status_code=303)
    spawn_worker(_db())
    return RedirectResponse("/questions", status_code=303)


@app.post("/api/questions/{question_id}/cancel")
async def api_question_cancel(request: Request, question_id: str):
    if not auth.is_authenticated(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    q = db.get_question(question_id, path=_db())
    if q is None:
        return JSONResponse({"error": "question not found"}, status_code=404)
    deleted = db.cancel_job(q.job_id, path=_db())
    return JSONResponse(
        {"ok": True, "action": "cancel", "job_id": q.job_id, "deleted_ids": deleted}
    )


@app.post("/api/questions/{question_id}/restart")
async def api_question_restart(request: Request, question_id: str):
    if not auth.is_authenticated(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    q = db.get_question(question_id, path=_db())
    if q is None:
        return JSONResponse({"error": "question not found"}, status_code=404)
    deleted = db.restart_job(q.job_id, path=_db())
    spawn_worker(_db())
    return JSONResponse(
        {"ok": True, "action": "restart", "job_id": q.job_id, "deleted_ids": deleted}
    )


@app.post("/api/questions/{question_id}/regenerate")
async def api_question_regenerate(request: Request, question_id: str):
    if not auth.is_authenticated(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        payload = regenerate_question(question_id, path=_db())
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"error": f"regenerate failed: {exc}"}, status_code=500)
    return JSONResponse({"ok": True, "action": "regenerate", "question": payload})


# --- custom answers archive ---


@app.get("/answers", response_class=HTMLResponse)
def answers_page(request: Request):
    if not auth.is_authenticated(request):
        return RedirectResponse("/login", status_code=303)
    db.ensure_db(_db())
    db.backfill_custom_answers(_db())
    items = db.list_custom_answers(path=_db(), limit=300)
    return templates.TemplateResponse(
        request, "answers.html", _ctx(request, items=items)
    )


# --- prompts ---


@app.get("/prompts", response_class=HTMLResponse)
def prompts_list(request: Request):
    if not auth.is_authenticated(request):
        return RedirectResponse("/login", status_code=303)
    rows = db.list_prompts(path=_db())
    # ensure all defaults visible even if seed lagged
    by_key = {r["key"]: r for r in rows}
    items = []
    for key in PROMPT_DEFAULTS:
        meta = PROMPT_DEFAULTS[key]
        row = by_key.get(key)
        items.append(
            {
                "key": key,
                "title": (row or {}).get("title") or meta["title"],
                "updated_at": (row or {}).get("updated_at"),
            }
        )
    return templates.TemplateResponse(request, "prompts.html", _ctx(request, prompts=items),
    )


@app.get("/prompts/{key:path}", response_class=HTMLResponse)
def prompt_edit(request: Request, key: str, saved: int | None = None):
    if not auth.is_authenticated(request):
        return RedirectResponse("/login", status_code=303)
    if key not in PROMPT_DEFAULTS:
        return HTMLResponse("Unknown prompt", status_code=404)
    body = get(key, path=_db())
    title = PROMPT_DEFAULTS[key]["title"]
    return templates.TemplateResponse(request, "prompt_edit.html", _ctx(
            request,
            key=key,
            title=title,
            body=body,
            saved=bool(saved),
            is_default=(body == default_body(key)),
        ),
    )


@app.post("/prompts/{key:path}")
async def prompt_save(
    request: Request,
    key: str,
    body: str = Form(""),
    action: str = Form("save"),
):
    if not auth.is_authenticated(request):
        return RedirectResponse("/login", status_code=303)
    if key not in PROMPT_DEFAULTS:
        return HTMLResponse("Unknown prompt", status_code=404)
    if action == "reset":
        reset(key, path=_db())
    else:
        save(key, body, path=_db())
    return RedirectResponse(f"/prompts/{key}?saved=1", status_code=303)


def main() -> None:
    import uvicorn

    host = os.getenv("WEB_HOST", "127.0.0.1")
    port = int(os.getenv("WEB_PORT", "8080"))
    uvicorn.run(
        "agent.web.app:app",
        host=host,
        port=port,
        reload=False,
    )


if __name__ == "__main__":
    main()
