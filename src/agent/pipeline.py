"""Pipeline stage orchestration for the worker (no LangGraph interrupt)."""

from __future__ import annotations

from typing import Any

from agent.article import generate_article, synthesize_article_brief
from agent.compare import compare_profiles
from agent.hitl_logic import (
    apply_early_answers,
    apply_solution_answer,
    build_early_questions,
    build_solution_question,
)
from agent.i18n import normalize_output_lang, set_output_lang
from agent.llm import MAX_TOPOLOGY_REGENS
from agent.models import ComponentProfile, GraphState
from agent.probe import probe_open_questions
from agent.report import build_report
from agent.research import normalize_part_numbers, research_component
from agent.topology import (
    critique_topology_vs_architecture,
    identify_topology_problems,
    propose_topology_solutions,
)

def _merge(state: dict, updates: dict | None) -> dict:
    if not updates:
        return state
    out = dict(state)
    for k, v in updates.items():
        # Overwrite from langgraph — unwrap if present
        if type(v).__name__ == "Overwrite":
            v = getattr(v, "value", v)
        out[k] = v
    return out


def initial_state(
    part_numbers: list[str],
    *,
    project_hint: str = "",
    task_hint: str = "",
    device_hint: str = "",
    object_hint: str = "",
    output_lang: str = "en",
    hitl: bool = True,
) -> dict[str, Any]:
    lang = normalize_output_lang(output_lang)
    set_output_lang(lang)
    state: dict[str, Any] = {
        "part_numbers": part_numbers,
        "project_hint": project_hint,
        "task_hint": task_hint,
        "device_hint": device_hint,
        "object_hint": object_hint,
        "output_lang": lang,
        "hitl": hitl,
        "hitl_early_applied": False,
        "profiles": [],
        "comparison": None,
        "open_questions": None,
        "article_brief": None,
        "topology_problems": None,
        "topology_solutions": None,
        "topology_feedback": "",
        "topology_regen_count": 0,
        "article": None,
        "report": "",
    }
    return _merge(state, normalize_part_numbers(state))  # type: ignore[arg-type]


def run_research(state: dict) -> dict:
    lang = normalize_output_lang(state.get("output_lang"))
    set_output_lang(lang)
    profiles: list[ComponentProfile] = []
    for pn in state["part_numbers"]:
        result = research_component({"part_number": pn, "output_lang": lang})
        profiles.extend(result["profiles"])
    return _merge(state, {"profiles": profiles})


def run_until_early_hitl(state: dict) -> dict:
    """Research → compare → probe → brief → topology(+critique)."""
    set_output_lang(state.get("output_lang"))
    state = run_research(state)
    state = _merge(state, compare_profiles(state))  # type: ignore[arg-type]
    state = _merge(state, probe_open_questions(state))  # type: ignore[arg-type]
    state = _merge(state, synthesize_article_brief(state))  # type: ignore[arg-type]

    while True:
        state = _merge(state, identify_topology_problems(state))  # type: ignore[arg-type]
        state = _merge(state, critique_topology_vs_architecture(state))  # type: ignore[arg-type]
        feedback = (state.get("topology_feedback") or "").strip()
        if not feedback:
            break
        if int(state.get("topology_regen_count") or 0) >= MAX_TOPOLOGY_REGENS:
            break
    return state


def early_questions_for_state(state: dict) -> list[dict]:
    return build_early_questions(state)  # type: ignore[arg-type]


def apply_early_and_continue_to_solution_q(state: dict, answers: object) -> dict:
    """After answers 1–3: apply → brief → solutions. Returns state plus solution question."""
    set_output_lang(state.get("output_lang"))
    state = _merge(state, apply_early_answers(state, answers))  # type: ignore[arg-type]
    state = _merge(state, synthesize_article_brief(state))  # type: ignore[arg-type]
    state = _merge(state, propose_topology_solutions(state))  # type: ignore[arg-type]
    return state


def solution_question_for_state(state: dict) -> dict | None:
    return build_solution_question(state)  # type: ignore[arg-type]


def finish_after_solution(state: dict, choice: object | None = None) -> dict:
    """After answer 4 (or auto): apply solution → article → report."""
    set_output_lang(state.get("output_lang"))
    if choice is not None:
        state = _merge(state, apply_solution_answer(state, choice))  # type: ignore[arg-type]
    state = _merge(state, generate_article(state))  # type: ignore[arg-type]
    state = _merge(state, build_report(state))  # type: ignore[arg-type]
    return state


def run_auto(state: dict) -> dict:
    """Full run without HITL questions."""
    set_output_lang(state.get("output_lang"))
    state = run_until_early_hitl(state)
    state = _merge(state, {"hitl_early_applied": True})
    state = _merge(state, synthesize_article_brief(state))  # type: ignore[arg-type]
    state = _merge(state, propose_topology_solutions(state))  # type: ignore[arg-type]
    return finish_after_solution(state, choice=None)

def state_to_serializable(state: dict) -> dict:
    """Serialize state for SQLite (Pydantic → dict)."""
    out: dict[str, Any] = {}
    for k, v in state.items():
        if hasattr(v, "model_dump"):
            out[k] = v.model_dump()
        elif isinstance(v, list) and v and hasattr(v[0], "model_dump"):
            out[k] = [x.model_dump() for x in v]
        else:
            out[k] = v
    return out


def state_from_serializable(data: dict) -> dict:
    """Restore state from JSON."""
    from agent.models import (
        ArticleBrief,
        ArticleDraft,
        ComparisonResult,
        ComponentProfile,
        ProbeResult,
        TopologyProblemSet,
        TopologySolutionSet,
    )

    out = dict(data)
    if out.get("profiles"):
        out["profiles"] = [ComponentProfile.model_validate(p) for p in out["profiles"]]
    if out.get("comparison"):
        out["comparison"] = ComparisonResult.model_validate(out["comparison"])
    if out.get("open_questions"):
        out["open_questions"] = ProbeResult.model_validate(out["open_questions"])
    if out.get("article_brief"):
        out["article_brief"] = ArticleBrief.model_validate(out["article_brief"])
    if out.get("topology_problems"):
        out["topology_problems"] = TopologyProblemSet.model_validate(
            out["topology_problems"]
        )
    if out.get("topology_solutions"):
        out["topology_solutions"] = TopologySolutionSet.model_validate(
            out["topology_solutions"]
        )
    if out.get("article"):
        out["article"] = ArticleDraft.model_validate(out["article"])
    return out
