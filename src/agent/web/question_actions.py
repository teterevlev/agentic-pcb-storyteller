"""Regenerate a single HITL question (options + source) from job state."""

from __future__ import annotations

from pathlib import Path

from agent import db
from agent.compare import compare_profiles
from agent.hitl_logic import build_early_questions, build_solution_question
from agent.i18n import set_output_lang
from agent.pipeline import (
    _merge,
    state_from_serializable,
    state_to_serializable,
)
from agent.probe import probe_open_questions
from agent.topology import identify_topology_problems, propose_topology_solutions


def _question_payload(q: db.Question, job: db.Job) -> dict:
    source = (q.context or {}).get("source") or {}
    # Legacy context fallback for older pending questions
    if not source:
        ctx = q.context or {}
        if q.step == "intent_hypothesis":
            source = {
                k: ctx[k]
                for k in ("contradiction", "contradiction_title", "synergy")
                if ctx.get(k)
            }
            if "contradiction_title" in source and "contradiction" not in source:
                source["contradiction"] = source.pop("contradiction_title")
        elif q.step == "open_question_hypothesis":
            source = {
                k: ctx[k]
                for k in ("target_part", "question", "open_question", "missing_slot", "source_claim")
                if ctx.get(k)
            }
            if "question" in source and "open_question" not in source:
                source["open_question"] = source.pop("question")
        elif q.step == "topology_problem":
            source = {k: ctx[k] for k in ("synergy", "open_question_hypothesis") if ctx.get(k)}
        elif q.step == "topology_solution":
            source = {
                "topology_problem": ctx.get("topology_problem") or ctx.get("problem") or ""
            }
    return {
        "id": q.id,
        "job_id": q.job_id,
        "step": q.step,
        "title": q.title,
        "prompt": q.prompt,
        "options": q.options,
        "source": source,
        "status": q.status,
        "answer_text": q.answer_text,
        "answer_mode": q.answer_mode,
        "answer_index": q.answer_index,
        "created_at": q.created_at,
        "answered_at": q.answered_at,
        "job": {
            "id": job.id,
            "part_numbers": job.part_numbers,
            "project_hint": job.project_hint,
            "task_hint": job.task_hint,
            "device_hint": job.device_hint,
            "object_hint": job.object_hint,
            "output_lang": job.output_lang,
            "auto": job.auto,
        },
    }


def regenerate_question(
    question_id: str, *, path: Path | str | None = None
) -> dict:
    """Re-run the LLM step for this question kind and refresh options/source."""
    q = db.get_question(question_id, path=path)
    if q is None:
        raise ValueError("question not found")
    if q.status != "pending":
        raise ValueError("only pending questions can be regenerated")
    job = db.get_job(q.job_id, path=path)
    if job is None:
        raise ValueError("job not found")
    if not job.state:
        raise ValueError("job has no state to regenerate from")

    state = state_from_serializable(job.state)
    set_output_lang(state.get("output_lang") or job.output_lang)

    if q.step == "intent_hypothesis":
        # Re-run compare (synergies + contradiction + intent hypotheses)
        state = _merge(state, compare_profiles(state))  # type: ignore[arg-type]
    elif q.step == "open_question_hypothesis":
        state = _merge(state, probe_open_questions(state))  # type: ignore[arg-type]
    elif q.step == "topology_problem":
        state = _merge(state, {"topology_feedback": ""})
        state = _merge(state, identify_topology_problems(state))  # type: ignore[arg-type]
    elif q.step == "topology_solution":
        state = _merge(state, propose_topology_solutions(state))  # type: ignore[arg-type]
    else:
        raise ValueError(f"unsupported step: {q.step}")

    built: dict | None = None
    if q.step == "topology_solution":
        built = build_solution_question(state)  # type: ignore[arg-type]
    else:
        for item in build_early_questions(state):  # type: ignore[arg-type]
            if item.get("kind") == q.step:
                built = item
                break
    if built is None:
        raise ValueError(f"could not rebuild question for step {q.step}")

    base_ctx = {
        "job_id": job.id,
        "part_numbers": job.part_numbers,
        "project_hint": job.project_hint,
        "task_hint": job.task_hint,
        "device_hint": job.device_hint,
        "object_hint": job.object_hint,
        "output_lang": job.output_lang,
        "auto": job.auto,
        "source": built.get("source") or {},
    }
    updated = db.update_question_content(
        question_id,
        title=built.get("title") or q.title,
        prompt=built.get("prompt") or q.prompt,
        options=list(built.get("options") or []),
        context=base_ctx,
        path=path,
    )

    # Persist regenerated stage artifacts + state
    stage_map = {
        "intent_hypothesis": ("comparison", state.get("comparison")),
        "open_question_hypothesis": ("open_questions", state.get("open_questions")),
        "topology_problem": ("topology_problems", state.get("topology_problems")),
        "topology_solution": ("topology_solutions", state.get("topology_solutions")),
    }
    stage, payload = stage_map[q.step]
    db.save_artifact(job.id, stage, payload, path=path)
    db.update_job(
        job.id,
        status="waiting_hitl",
        state=state_to_serializable(state),
        path=path,
    )
    return _question_payload(updated, job)
