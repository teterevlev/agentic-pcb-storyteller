"""SQLite storage for jobs, artifacts, questions, worker meta."""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

DEFAULT_DB = Path(os.getenv("PCB_DB", "data/pcb.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    part_numbers_json TEXT NOT NULL,
    project_hint TEXT NOT NULL DEFAULT '',
    task_hint TEXT NOT NULL DEFAULT '',
    device_hint TEXT NOT NULL DEFAULT '',
    object_hint TEXT NOT NULL DEFAULT '',
    output_lang TEXT NOT NULL DEFAULT 'en',
    auto INTEGER NOT NULL DEFAULT 0,
    state_json TEXT,
    error TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS job_artifacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at REAL NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(id)
);

CREATE TABLE IF NOT EXISTS questions (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    step TEXT NOT NULL,
    batch_id TEXT,
    status TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    prompt TEXT NOT NULL DEFAULT '',
    context_json TEXT NOT NULL DEFAULT '{}',
    options_json TEXT NOT NULL DEFAULT '[]',
    answer_text TEXT,
    answer_mode TEXT,
    answer_index INTEGER,
    created_at REAL NOT NULL,
    answered_at REAL,
    FOREIGN KEY (job_id) REFERENCES jobs(id)
);

CREATE TABLE IF NOT EXISTS worker_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS prompts (
    key TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS hint_presets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_hint TEXT NOT NULL DEFAULT '',
    task_hint TEXT NOT NULL DEFAULT '',
    device_hint TEXT NOT NULL DEFAULT '',
    object_hint TEXT NOT NULL DEFAULT '',
    use_count INTEGER NOT NULL DEFAULT 0,
    last_used_at REAL NOT NULL,
    UNIQUE(project_hint, task_hint, device_hint, object_hint)
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_questions_status ON questions(status);
CREATE INDEX IF NOT EXISTS idx_questions_job ON questions(job_id);
"""


@dataclass
class Job:
    id: str
    status: str
    part_numbers: list[str]
    project_hint: str
    task_hint: str
    device_hint: str
    object_hint: str
    output_lang: str
    auto: bool
    state: dict | None
    error: str | None
    created_at: float
    updated_at: float


@dataclass
class Question:
    id: str
    job_id: str
    step: str
    batch_id: str | None
    status: str
    title: str
    prompt: str
    context: dict
    options: list[str]
    answer_text: str | None
    answer_mode: str | None
    answer_index: int | None
    created_at: float
    answered_at: float | None


def _migrate_jobs(conn: sqlite3.Connection) -> None:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}
    if "output_lang" not in cols:
        conn.execute(
            "ALTER TABLE jobs ADD COLUMN output_lang TEXT NOT NULL DEFAULT 'en'"
        )


_PROMPTS_VERSION_KEY = "prompts_defaults_version"


def ensure_db(path: Path | str | None = None) -> Path:
    db_path = Path(path or DEFAULT_DB)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)
        _migrate_jobs(conn)
    seed_prompts(db_path)
    return db_path


def seed_prompts(path: Path | str | None = None) -> None:
    """Insert missing defaults. On catalog version bump, replace all prompt bodies."""
    from agent.prompts.defaults import PROMPT_DEFAULTS, PROMPT_DEFAULTS_VERSION

    now = _now()
    with connect(path) as conn:
        row = conn.execute(
            "SELECT value FROM app_settings WHERE key = ?",
            (_PROMPTS_VERSION_KEY,),
        ).fetchone()
        current = row["value"] if row else None
        version_changed = current != PROMPT_DEFAULTS_VERSION

        for key, meta in PROMPT_DEFAULTS.items():
            existing = conn.execute(
                "SELECT body FROM prompts WHERE key = ?", (key,)
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO prompts (key, title, body, updated_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (key, meta["title"], meta["body"], now),
                )
            elif version_changed:
                conn.execute(
                    """
                    UPDATE prompts SET title = ?, body = ?, updated_at = ?
                    WHERE key = ?
                    """,
                    (meta["title"], meta["body"], now, key),
                )

        conn.execute(
            """
            INSERT INTO app_settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (_PROMPTS_VERSION_KEY, PROMPT_DEFAULTS_VERSION),
        )


def get_prompt_body(key: str, *, path: Path | str | None = None) -> str | None:
    ensure_db(path)
    with connect(path) as conn:
        row = conn.execute(
            "SELECT body FROM prompts WHERE key = ?", (key,)
        ).fetchone()
    return row["body"] if row else None


def get_prompt_row(key: str, *, path: Path | str | None = None) -> dict | None:
    ensure_db(path)
    with connect(path) as conn:
        row = conn.execute(
            "SELECT key, title, body, updated_at FROM prompts WHERE key = ?",
            (key,),
        ).fetchone()
    if not row:
        return None
    return {
        "key": row["key"],
        "title": row["title"],
        "body": row["body"],
        "updated_at": row["updated_at"],
    }


def list_prompts(*, path: Path | str | None = None) -> list[dict]:
    ensure_db(path)
    with connect(path) as conn:
        rows = conn.execute(
            "SELECT key, title, updated_at FROM prompts ORDER BY key ASC"
        ).fetchall()
    return [
        {"key": r["key"], "title": r["title"], "updated_at": r["updated_at"]}
        for r in rows
    ]


def upsert_prompt(
    key: str,
    *,
    title: str,
    body: str,
    path: Path | str | None = None,
) -> None:
    ensure_db(path)
    with connect(path) as conn:
        conn.execute(
            """
            INSERT INTO prompts (key, title, body, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                title = excluded.title,
                body = excluded.body,
                updated_at = excluded.updated_at
            """,
            (key, title, body, _now()),
        )


def record_hint_usage(
    *,
    project_hint: str,
    task_hint: str,
    device_hint: str,
    object_hint: str,
    path: Path | str | None = None,
) -> None:
    """Save hints as last_* and upsert preset when any field is non-empty."""
    ensure_db(path)
    now = _now()
    with connect(path) as conn:
        for k, v in (
            ("last_project_hint", project_hint),
            ("last_task_hint", task_hint),
            ("last_device_hint", device_hint),
            ("last_object_hint", object_hint),
        ):
            conn.execute(
                """
                INSERT INTO app_settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (k, v),
            )
        if any([project_hint, task_hint, device_hint, object_hint]):
            conn.execute(
                """
                INSERT INTO hint_presets (
                    project_hint, task_hint, device_hint, object_hint,
                    use_count, last_used_at
                ) VALUES (?, ?, ?, ?, 1, ?)
                ON CONFLICT(project_hint, task_hint, device_hint, object_hint)
                DO UPDATE SET
                    use_count = use_count + 1,
                    last_used_at = excluded.last_used_at
                """,
                (project_hint, task_hint, device_hint, object_hint, now),
            )


def get_last_hints(*, path: Path | str | None = None) -> dict[str, str]:
    ensure_db(path)
    keys = (
        "last_project_hint",
        "last_task_hint",
        "last_device_hint",
        "last_object_hint",
    )
    out = {
        "project_hint": "",
        "task_hint": "",
        "device_hint": "",
        "object_hint": "",
    }
    with connect(path) as conn:
        for sk, field in zip(
            keys,
            ("project_hint", "task_hint", "device_hint", "object_hint"),
            strict=True,
        ):
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = ?", (sk,)
            ).fetchone()
            if row:
                out[field] = row["value"] or ""
    return out


def list_hint_presets(
    *, path: Path | str | None = None, limit: int = 20
) -> list[dict]:
    ensure_db(path)
    with connect(path) as conn:
        rows = conn.execute(
            """
            SELECT id, project_hint, task_hint, device_hint, object_hint,
                   use_count, last_used_at
            FROM hint_presets
            ORDER BY last_used_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "project_hint": r["project_hint"],
            "task_hint": r["task_hint"],
            "device_hint": r["device_hint"],
            "object_hint": r["object_hint"],
            "use_count": r["use_count"],
            "last_used_at": r["last_used_at"],
        }
        for r in rows
    ]


def get_hint_preset(preset_id: int, *, path: Path | str | None = None) -> dict | None:
    ensure_db(path)
    with connect(path) as conn:
        row = conn.execute(
            """
            SELECT id, project_hint, task_hint, device_hint, object_hint
            FROM hint_presets WHERE id = ?
            """,
            (preset_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "project_hint": row["project_hint"],
        "task_hint": row["task_hint"],
        "device_hint": row["device_hint"],
        "object_hint": row["object_hint"],
    }


def list_artifacts(job_id: str, *, path: Path | str | None = None) -> list[dict]:
    ensure_db(path)
    with connect(path) as conn:
        rows = conn.execute(
            """
            SELECT id, stage, payload_json, created_at
            FROM job_artifacts WHERE job_id = ?
            ORDER BY id ASC
            """,
            (job_id,),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "stage": r["stage"],
            "payload": json.loads(r["payload_json"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


@contextmanager
def connect(path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    db_path = Path(path or DEFAULT_DB)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=60)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _now() -> float:
    return time.time()


def _job_from_row(row: sqlite3.Row) -> Job:
    from agent.i18n import normalize_output_lang

    state = json.loads(row["state_json"]) if row["state_json"] else None
    raw_lang = row["output_lang"] if "output_lang" in row.keys() else "en"
    return Job(
        id=row["id"],
        status=row["status"],
        part_numbers=json.loads(row["part_numbers_json"]),
        project_hint=row["project_hint"] or "",
        task_hint=row["task_hint"] or "",
        device_hint=row["device_hint"] or "",
        object_hint=row["object_hint"] or "",
        output_lang=normalize_output_lang(raw_lang),
        auto=bool(row["auto"]),
        state=state,
        error=row["error"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _question_from_row(row: sqlite3.Row) -> Question:
    return Question(
        id=row["id"],
        job_id=row["job_id"],
        step=row["step"],
        batch_id=row["batch_id"],
        status=row["status"],
        title=row["title"] or "",
        prompt=row["prompt"] or "",
        context=json.loads(row["context_json"] or "{}"),
        options=json.loads(row["options_json"] or "[]"),
        answer_text=row["answer_text"],
        answer_mode=row["answer_mode"],
        answer_index=row["answer_index"],
        created_at=row["created_at"],
        answered_at=row["answered_at"],
    )


def create_job(
    part_numbers: list[str],
    *,
    project_hint: str = "",
    task_hint: str = "",
    device_hint: str = "",
    object_hint: str = "",
    output_lang: str = "en",
    auto: bool = False,
    path: Path | str | None = None,
) -> Job:
    from agent.i18n import normalize_output_lang

    ensure_db(path)
    lang = normalize_output_lang(output_lang)
    job_id = str(uuid.uuid4())
    now = _now()
    with connect(path) as conn:
        conn.execute(
            """
            INSERT INTO jobs (
                id, status, part_numbers_json, project_hint, task_hint,
                device_hint, object_hint, output_lang, auto, state_json, error,
                created_at, updated_at
            ) VALUES (?, 'queued', ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?)
            """,
            (
                job_id,
                json.dumps(part_numbers, ensure_ascii=False),
                project_hint,
                task_hint,
                device_hint,
                object_hint,
                lang,
                1 if auto else 0,
                now,
                now,
            ),
        )
    record_hint_usage(
        project_hint=project_hint,
        task_hint=task_hint,
        device_hint=device_hint,
        object_hint=object_hint,
        path=path,
    )
    job = get_job(job_id, path=path)
    assert job is not None
    return job


def get_job(job_id: str, *, path: Path | str | None = None) -> Job | None:
    ensure_db(path)
    with connect(path) as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return _job_from_row(row) if row else None


def list_jobs(*, path: Path | str | None = None, limit: int = 50) -> list[Job]:
    ensure_db(path)
    with connect(path) as conn:
        rows = conn.execute(
            "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [_job_from_row(r) for r in rows]


def update_job(
    job_id: str,
    *,
    status: str | None = None,
    state: dict | None = None,
    error: str | None = None,
    path: Path | str | None = None,
) -> None:
    fields: list[str] = ["updated_at = ?"]
    values: list[Any] = [_now()]
    if status is not None:
        fields.append("status = ?")
        values.append(status)
    if state is not None:
        fields.append("state_json = ?")
        values.append(json.dumps(state, ensure_ascii=False))
    if error is not None:
        fields.append("error = ?")
        values.append(error)
    values.append(job_id)
    with connect(path) as conn:
        conn.execute(
            f"UPDATE jobs SET {', '.join(fields)} WHERE id = ?",
            values,
        )


def claim_next_queued_job(*, path: Path | str | None = None) -> Job | None:
    """Atomically claim next queued job → running."""
    ensure_db(path)
    with connect(path) as conn:
        row = conn.execute(
            "SELECT id FROM jobs WHERE status = 'queued' ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        job_id = row["id"]
        cur = conn.execute(
            """
            UPDATE jobs SET status = 'running', updated_at = ?
            WHERE id = ? AND status = 'queued'
            """,
            (_now(), job_id),
        )
        if cur.rowcount != 1:
            return None
    return get_job(job_id, path=path)


def save_artifact(
    job_id: str,
    stage: str,
    payload: Any,
    *,
    path: Path | str | None = None,
) -> None:
    if hasattr(payload, "model_dump"):
        payload = payload.model_dump()
    elif isinstance(payload, list) and payload and hasattr(payload[0], "model_dump"):
        payload = [x.model_dump() for x in payload]
    with connect(path) as conn:
        conn.execute(
            """
            INSERT INTO job_artifacts (job_id, stage, payload_json, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (job_id, stage, json.dumps(payload, ensure_ascii=False), _now()),
        )


def get_artifact(
    job_id: str,
    stage: str,
    *,
    path: Path | str | None = None,
) -> Any | None:
    with connect(path) as conn:
        row = conn.execute(
            """
            SELECT payload_json FROM job_artifacts
            WHERE job_id = ? AND stage = ?
            ORDER BY id DESC LIMIT 1
            """,
            (job_id, stage),
        ).fetchone()
    return json.loads(row["payload_json"]) if row else None


def enqueue_questions(
    job_id: str,
    questions: list[dict],
    *,
    batch_id: str | None = None,
    context: dict | None = None,
    path: Path | str | None = None,
) -> list[Question]:
    """Create pending questions from build_*_question payload."""
    ensure_db(path)
    batch = batch_id or str(uuid.uuid4())
    base_ctx = context or {}
    created: list[Question] = []
    now = _now()
    with connect(path) as conn:
        for q in questions:
            qid = str(uuid.uuid4())
            ctx = {**base_ctx, **{k: v for k, v in q.items() if k not in {
                "id", "kind", "title", "prompt", "options"
            }}}
            conn.execute(
                """
                INSERT INTO questions (
                    id, job_id, step, batch_id, status, title, prompt,
                    context_json, options_json, created_at
                ) VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)
                """,
                (
                    qid,
                    job_id,
                    q.get("kind") or q.get("id") or "unknown",
                    batch,
                    q.get("title") or "",
                    q.get("prompt") or "",
                    json.dumps(ctx, ensure_ascii=False),
                    json.dumps(q.get("options") or [], ensure_ascii=False),
                    now,
                ),
            )
            created.append(
                Question(
                    id=qid,
                    job_id=job_id,
                    step=q.get("kind") or q.get("id") or "unknown",
                    batch_id=batch,
                    status="pending",
                    title=q.get("title") or "",
                    prompt=q.get("prompt") or "",
                    context=ctx,
                    options=list(q.get("options") or []),
                    answer_text=None,
                    answer_mode=None,
                    answer_index=None,
                    created_at=now,
                    answered_at=None,
                )
            )
    return created


def list_pending_questions(*, path: Path | str | None = None) -> list[Question]:
    ensure_db(path)
    with connect(path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM questions WHERE status = 'pending'
            ORDER BY created_at ASC
            """
        ).fetchall()
    return [_question_from_row(r) for r in rows]


def get_question(question_id: str, *, path: Path | str | None = None) -> Question | None:
    ensure_db(path)
    with connect(path) as conn:
        row = conn.execute(
            "SELECT * FROM questions WHERE id = ?", (question_id,)
        ).fetchone()
    return _question_from_row(row) if row else None


def answer_question(
    question_id: str,
    *,
    index: int | None = None,
    text: str | None = None,
    path: Path | str | None = None,
) -> Question:
    q = get_question(question_id, path=path)
    if q is None:
        raise ValueError(f"question not found: {question_id}")
    if q.status != "pending":
        raise ValueError(f"question already answered: {question_id}")
    if index is not None:
        if index < 1 or index > len(q.options):
            raise ValueError(f"index out of range 1..{len(q.options)}")
        mode = "index"
        answer_text = q.options[index - 1]
        answer_index = index - 1
    elif text is not None and text.strip():
        mode = "custom"
        answer_text = text.strip()
        answer_index = None
    else:
        raise ValueError("either --index or --text is required")
    now = _now()
    with connect(path) as conn:
        conn.execute(
            """
            UPDATE questions SET status = 'answered', answer_text = ?,
                answer_mode = ?, answer_index = ?, answered_at = ?
            WHERE id = ? AND status = 'pending'
            """,
            (answer_text, mode, answer_index, now, question_id),
        )
    out = get_question(question_id, path=path)
    assert out is not None
    return out


def questions_for_job(
    job_id: str,
    *,
    batch_id: str | None = None,
    path: Path | str | None = None,
) -> list[Question]:
    ensure_db(path)
    with connect(path) as conn:
        if batch_id:
            rows = conn.execute(
                """
                SELECT * FROM questions WHERE job_id = ? AND batch_id = ?
                ORDER BY created_at ASC
                """,
                (job_id, batch_id),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM questions WHERE job_id = ?
                ORDER BY created_at ASC
                """,
                (job_id,),
            ).fetchall()
    return [_question_from_row(r) for r in rows]


def batch_fully_answered(
    job_id: str,
    batch_id: str,
    *,
    path: Path | str | None = None,
) -> bool:
    qs = questions_for_job(job_id, batch_id=batch_id, path=path)
    return bool(qs) and all(q.status == "answered" for q in qs)


def find_resumable_jobs(*, path: Path | str | None = None) -> list[Job]:
    """Jobs in waiting_hitl whose pending questions for the current step are all answered."""
    ensure_db(path)
    with connect(path) as conn:
        rows = conn.execute(
            "SELECT * FROM jobs WHERE status = 'waiting_hitl' ORDER BY updated_at ASC"
        ).fetchall()
    jobs = [_job_from_row(r) for r in rows]
    resumable: list[Job] = []
    for job in jobs:
        pending = [
            q
            for q in questions_for_job(job.id, path=path)
            if q.status == "pending"
        ]
        if pending:
            continue
        answered = [
            q
            for q in questions_for_job(job.id, path=path)
            if q.status == "answered"
        ]
        if answered:
            resumable.append(job)
    return resumable


def has_work(*, path: Path | str | None = None) -> bool:
    ensure_db(path)
    with connect(path) as conn:
        q = conn.execute(
            "SELECT 1 FROM jobs WHERE status = 'queued' LIMIT 1"
        ).fetchone()
        if q:
            return True
    return bool(find_resumable_jobs(path=path))


def set_worker_meta(key: str, value: str, *, path: Path | str | None = None) -> None:
    ensure_db(path)
    with connect(path) as conn:
        conn.execute(
            """
            INSERT INTO worker_meta (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )


def get_worker_meta(key: str, *, path: Path | str | None = None) -> str | None:
    ensure_db(path)
    with connect(path) as conn:
        row = conn.execute(
            "SELECT value FROM worker_meta WHERE key = ?", (key,)
        ).fetchone()
    return row["value"] if row else None


def answers_as_hitl_payload(questions: list[Question]) -> dict:
    """Convert answered questions to apply_early_answers / apply_solution format."""
    answers: dict[str, object] = {}
    for q in questions:
        if q.status != "answered":
            continue
        if q.answer_mode == "index" and q.answer_index is not None:
            answers[q.step] = {"mode": "index", "index": q.answer_index}
        else:
            answers[q.step] = {"mode": "custom", "text": q.answer_text or ""}
    return {"answers": answers}
