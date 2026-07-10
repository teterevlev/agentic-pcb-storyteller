"""Worker: drain job queue from SQLite."""

from __future__ import annotations

import argparse
import fcntl
import os
import sys
import time
import traceback
import uuid
from pathlib import Path

from agent import db
from agent.i18n import set_output_lang
from agent.pipeline import (
    early_questions_for_state,
    finish_after_solution,
    apply_early_and_continue_to_solution_q,
    initial_state,
    run_auto,
    run_until_early_hitl,
    solution_question_for_state,
    state_from_serializable,
    state_to_serializable,
)


def _lock_path(db_path: Path) -> Path:
    return db_path.with_suffix(db_path.suffix + ".worker.lock")


def _acquire_lock(db_path: Path):
    lock_file = open(_lock_path(db_path), "w")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_file.close()
        return None
    lock_file.write(str(os.getpid()))
    lock_file.flush()
    return lock_file


def _persist_stage(job_id: str, stage: str, payload, db_path: Path) -> None:
    db.save_artifact(job_id, stage, payload, path=db_path)


def _job_context(job: db.Job) -> dict:
    return {
        "job_id": job.id,
        "part_numbers": job.part_numbers,
        "project_hint": job.project_hint,
        "task_hint": job.task_hint,
        "device_hint": job.device_hint,
        "object_hint": job.object_hint,
        "output_lang": job.output_lang,
        "auto": job.auto,
    }


def _process_new_job(job: db.Job, db_path: Path) -> None:
    print(
        f"[worker] job {job.id[:8]}… start "
        f"({'auto' if job.auto else 'hitl'}, lang={job.output_lang})",
        flush=True,
    )
    state = initial_state(
        job.part_numbers,
        project_hint=job.project_hint,
        task_hint=job.task_hint,
        device_hint=job.device_hint,
        object_hint=job.object_hint,
        output_lang=job.output_lang,
        hitl=not job.auto,
    )
    if job.auto:
        state = run_auto(state)
        _persist_stage(job.id, "profiles", state.get("profiles"), db_path)
        _persist_stage(job.id, "comparison", state.get("comparison"), db_path)
        _persist_stage(job.id, "open_questions", state.get("open_questions"), db_path)
        _persist_stage(job.id, "article_brief", state.get("article_brief"), db_path)
        _persist_stage(job.id, "topology_problems", state.get("topology_problems"), db_path)
        _persist_stage(job.id, "topology_solutions", state.get("topology_solutions"), db_path)
        _persist_stage(job.id, "article", state.get("article"), db_path)
        _persist_stage(job.id, "report", state.get("report"), db_path)
        db.update_job(
            job.id,
            status="done",
            state=state_to_serializable(state),
            path=db_path,
        )
        print(f"[worker] job {job.id[:8]}… done", flush=True)
        return

    state = run_until_early_hitl(state)
    _persist_stage(job.id, "profiles", state.get("profiles"), db_path)
    _persist_stage(job.id, "comparison", state.get("comparison"), db_path)
    _persist_stage(job.id, "open_questions", state.get("open_questions"), db_path)
    _persist_stage(job.id, "article_brief", state.get("article_brief"), db_path)
    _persist_stage(job.id, "topology_problems", state.get("topology_problems"), db_path)

    questions = early_questions_for_state(state)
    batch_id = str(uuid.uuid4())
    ctx = _job_context(job)
    if state.get("comparison"):
        ctx["contradiction_title"] = state["comparison"].contradiction.title
        ctx["synergy"] = state["comparison"].synergies.primary.explanation
    db.enqueue_questions(
        job.id, questions, batch_id=batch_id, context=ctx, path=db_path
    )
    db.update_job(
        job.id,
        status="waiting_hitl",
        state=state_to_serializable(state),
        path=db_path,
    )
    print(
        f"[worker] job {job.id[:8]}… waiting_hitl ({len(questions)} questions)",
        flush=True,
    )


def _resume_job(job: db.Job, db_path: Path) -> None:
    print(f"[worker] job {job.id[:8]}… resume", flush=True)
    if not job.state:
        raise RuntimeError(f"job {job.id} has no state to resume")
    state = state_from_serializable(job.state)
    if not state.get("output_lang"):
        state["output_lang"] = job.output_lang
    set_output_lang(state.get("output_lang") or job.output_lang)
    all_q = db.questions_for_job(job.id, path=db_path)
    answered = [q for q in all_q if q.status == "answered"]
    pending = [q for q in all_q if q.status == "pending"]
    if pending:
        return

    steps = {q.step for q in answered}
    has_solution = "topology_solution" in steps
    has_early = bool(
        steps
        & {
            "intent_hypothesis",
            "open_question_hypothesis",
            "topology_problem",
        }
    )

    if has_solution:
        sol_qs = [q for q in answered if q.step == "topology_solution"]
        sol = sol_qs[-1]
        choice = (
            {"mode": "index", "index": sol.answer_index}
            if sol.answer_mode == "index" and sol.answer_index is not None
            else {"mode": "custom", "text": sol.answer_text or ""}
        )
        state = finish_after_solution(state, choice)
        _persist_stage(job.id, "article", state.get("article"), db_path)
        _persist_stage(job.id, "report", state.get("report"), db_path)
        db.update_job(
            job.id,
            status="done",
            state=state_to_serializable(state),
            path=db_path,
        )
        print(f"[worker] job {job.id[:8]}… done", flush=True)
        return

    if has_early and not state.get("topology_solutions"):
        # apply early answers → solutions → question 4
        early_qs = [
            q
            for q in answered
            if q.step
            in {
                "intent_hypothesis",
                "open_question_hypothesis",
                "topology_problem",
            }
        ]
        payload = db.answers_as_hitl_payload(early_qs)
        state = apply_early_and_continue_to_solution_q(state, payload)
        _persist_stage(job.id, "article_brief", state.get("article_brief"), db_path)
        _persist_stage(
            job.id, "topology_problems", state.get("topology_problems"), db_path
        )
        _persist_stage(
            job.id, "topology_solutions", state.get("topology_solutions"), db_path
        )
        sq = solution_question_for_state(state)
        if sq is None:
            state = finish_after_solution(state, None)
            _persist_stage(job.id, "article", state.get("article"), db_path)
            _persist_stage(job.id, "report", state.get("report"), db_path)
            db.update_job(
                job.id,
                status="done",
                state=state_to_serializable(state),
                path=db_path,
            )
            return
        batch_id = str(uuid.uuid4())
        ctx = _job_context(job)
        ctx["problem"] = (
            state["topology_problems"].primary
            if state.get("topology_problems")
            else ""
        )
        db.enqueue_questions(
            job.id, [sq], batch_id=batch_id, context=ctx, path=db_path
        )
        db.update_job(
            job.id,
            status="waiting_hitl",
            state=state_to_serializable(state),
            path=db_path,
        )
        print(f"[worker] job {job.id[:8]}… waiting solution HITL", flush=True)
        return

    # Already have solutions in state, waiting for solution answer that is now present
    if state.get("topology_solutions") and has_solution is False:
        # still waiting — shouldn't be in resumable
        return


def process_once(db_path: Path) -> bool:
    """Single tick: resume or claim. True if work was done."""
    did = False
    for job in db.find_resumable_jobs(path=db_path):
        db.update_job(job.id, status="running", path=db_path)
        try:
            _resume_job(job, db_path)
        except Exception as exc:
            db.update_job(
                job.id,
                status="failed",
                error=f"{exc}\n{traceback.format_exc()}",
                path=db_path,
            )
            print(f"[worker] job {job.id[:8]}… failed: {exc}", flush=True)
        did = True

    job = db.claim_next_queued_job(path=db_path)
    if job is not None:
        try:
            _process_new_job(job, db_path)
        except Exception as exc:
            db.update_job(
                job.id,
                status="failed",
                error=f"{exc}\n{traceback.format_exc()}",
                path=db_path,
            )
            print(f"[worker] job {job.id[:8]}… failed: {exc}", flush=True)
        did = True
    return did


def run_worker(db_path: Path, *, idle_passes: int = 2) -> int:
    db.ensure_db(db_path)
    lock = _acquire_lock(db_path)
    if lock is None:
        print("[worker] already running, exit", flush=True)
        return 0
    try:
        db.set_worker_meta("pid", str(os.getpid()), path=db_path)
        db.set_worker_meta("heartbeat", str(time.time()), path=db_path)
        idle = 0
        while idle < idle_passes:
            worked = process_once(db_path)
            db.set_worker_meta("heartbeat", str(time.time()), path=db_path)
            if worked:
                idle = 0
            else:
                idle += 1
                if idle < idle_passes:
                    time.sleep(0.2)
        print("[worker] queue empty, exit", flush=True)
        return 0
    finally:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        finally:
            lock.close()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="PCB describer worker")
    p.add_argument(
        "--db",
        type=Path,
        default=Path(os.getenv("PCB_DB", "data/pcb.db")),
        help="Path to SQLite database",
    )
    p.add_argument(
        "--idle-passes",
        type=int,
        default=2,
        help="Number of idle passes before exit",
    )
    args = p.parse_args(argv)
    return run_worker(args.db, idle_passes=args.idle_passes)


if __name__ == "__main__":
    raise SystemExit(main())
