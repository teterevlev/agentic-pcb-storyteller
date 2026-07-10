"""UI: submit / questions / answer / results (+ spawn worker)."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from agent import db


def default_db() -> Path:
    return Path(os.getenv("PCB_DB", "data/pcb.db"))


def spawn_worker(db_path: Path) -> None:
    """Start worker subprocess if not running (lock held is OK)."""
    env = os.environ.copy()
    env["PCB_DB"] = str(db_path.resolve())
    # Detach: do not wait for completion
    subprocess.Popen(
        [sys.executable, "-m", "agent.worker", "--db", str(db_path.resolve())],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    # give the worker a moment to acquire the lock
    time.sleep(0.05)


def cmd_submit(args: argparse.Namespace) -> int:
    db_path = args.db
    job = db.create_job(
        args.part_numbers,
        project_hint=args.project or "",
        task_hint=args.task or "",
        device_hint=args.device or "",
        object_hint=args.object_hint or "",
        output_lang=args.lang,
        auto=not bool(args.hitl),
        path=db_path,
    )
    mode = "hitl" if args.hitl else "auto"
    print(f"job_id={job.id}")
    print(f"status={job.status} mode={mode} lang={job.output_lang}")
    print(f"parts={', '.join(job.part_numbers)}")
    spawn_worker(db_path)
    print("worker spawned")
    return 0


def cmd_questions(args: argparse.Namespace) -> int:
    db_path = args.db
    pending = db.list_pending_questions(path=db_path)
    if not pending:
        print("No unanswered questions.")
        return 0
    for q in pending:
        job = db.get_job(q.job_id, path=db_path)
        parts = ", ".join(job.part_numbers) if job else "?"
        print("=" * 72)
        print(f"question_id: {q.id}")
        print(f"job_id:      {q.job_id}")
        print(f"BOM:         {parts}")
        if job:
            if job.project_hint:
                print(f"project:     {job.project_hint}")
            if job.device_hint:
                print(f"device:      {job.device_hint}")
        ctx = q.context or {}
        if ctx.get("contradiction_title"):
            print(f"contradiction: {ctx['contradiction_title']}")
        if ctx.get("question"):
            print(f"open_q:      {ctx['question']}")
        if ctx.get("problem"):
            print(f"problem:     {ctx['problem']}")
        print(f"step:        {q.step}")
        print(f"title:       {q.title}")
        if q.prompt:
            print(q.prompt)
        print()
        for i, opt in enumerate(q.options, 1):
            print(f"  [{i}] {opt}")
        print()
    return 0


def cmd_answer(args: argparse.Namespace) -> int:
    db_path = args.db
    q = db.answer_question(
        args.question_id,
        index=args.index,
        text=args.text,
        path=db_path,
    )
    print(f"answered {q.id} ({q.step}): {q.answer_text}")
    spawn_worker(db_path)
    print("worker spawned")
    return 0


def cmd_results(args: argparse.Namespace) -> int:
    db_path = args.db
    job_id = args.job_id
    if not job_id:
        jobs = db.list_jobs(path=db_path, limit=1)
        if not jobs:
            print("No jobs.", file=sys.stderr)
            return 1
        job_id = jobs[0].id
    job = db.get_job(job_id, path=db_path)
    if job is None:
        print(f"job not found: {job_id}", file=sys.stderr)
        return 1
    print(f"job_id={job.id} status={job.status}")
    if job.error:
        print(f"error:\n{job.error}", file=sys.stderr)
    if args.article_only:
        art = db.get_artifact(job.id, "article", path=db_path)
        if not art:
            print("(article not ready yet)")
            return 0
        text = art.get("full_text") if isinstance(art, dict) else str(art)
        print(text)
        return 0
    report = db.get_artifact(job.id, "report", path=db_path)
    if report is None:
        print("(report not ready yet; status=%s)" % job.status)
        # show brief artifact status
        for stage in (
            "profiles",
            "comparison",
            "topology_problems",
            "topology_solutions",
            "article",
        ):
            if db.get_artifact(job.id, stage, path=db_path) is not None:
                print(f"  artifact: {stage}")
        return 0
    print(report if isinstance(report, str) else str(report))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    db_path = args.db
    jobs = db.list_jobs(path=db_path, limit=args.limit)
    if not jobs:
        print("No jobs.")
        return 0
    pending = db.list_pending_questions(path=db_path)
    print(f"pending_questions={len(pending)}")
    pid = db.get_worker_meta("pid", path=db_path)
    hb = db.get_worker_meta("heartbeat", path=db_path)
    print(f"worker_meta pid={pid} heartbeat={hb}")
    for j in jobs:
        print(
            f"{j.id[:8]}…  {j.status:12}  auto={int(j.auto)}  "
            f"lang={j.output_lang}  {', '.join(j.part_numbers)}"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="PCB describer UI: jobs / questions / results"
    )
    p.add_argument(
        "--db",
        type=Path,
        default=default_db(),
        help="Path to SQLite database (or set PCB_DB)",
    )
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser(
        "submit",
        help=(
            "Create a job and start the worker. "
            "Default auto mode uses primary choices everywhere without questions. "
            "With --hitl, prompts the user for choices."
        ),
    )
    s.add_argument("part_numbers", nargs="+")
    s.add_argument(
        "--hitl",
        action="store_true",
        help="Human-in-the-loop: prompt for option choices",
    )
    s.add_argument("--project", default="")
    s.add_argument("--task", default="")
    s.add_argument("--device", default="")
    s.add_argument("--object", dest="object_hint", default="")
    s.add_argument(
        "--lang",
        choices=["en", "ru"],
        default="en",
        help="Generation language en|ru (default: en)",
    )
    s.set_defaults(func=cmd_submit)

    q = sub.add_parser("questions", help="Show unanswered questions")
    q.set_defaults(func=cmd_questions)

    a = sub.add_parser("answer", help="Answer a question")
    a.add_argument("question_id")
    g = a.add_mutually_exclusive_group(required=True)
    g.add_argument("--index", type=int, help="Option number (1-based)")
    g.add_argument("--text", type=str, help="Custom answer text")
    a.set_defaults(func=cmd_answer)

    r = sub.add_parser("results", help="Show job results")
    r.add_argument("job_id", nargs="?", default=None)
    r.add_argument("--article-only", action="store_true")
    r.set_defaults(func=cmd_results)

    st = sub.add_parser("status", help="Job status")
    st.add_argument("--limit", type=int, default=20)
    st.set_defaults(func=cmd_status)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    db.ensure_db(args.db)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
