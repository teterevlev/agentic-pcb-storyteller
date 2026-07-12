"""Topology problems, critique, solutions."""

from __future__ import annotations

from agent.hitl_logic import _hitl_enabled
from agent.llm import MAX_TOPOLOGY_REGENS, compare_model
from agent.models import GraphState, TopologyCritique, TopologyProblemSet, TopologySolutionSet
from agent.prompts import render
from agent.research import _ordered_profiles


def route_after_article_brief(state: GraphState) -> str:
    """After first brief → topology; after HITL 1–3 → solutions directly."""
    if state.get("hitl_early_applied"):
        return "propose_topology_solutions"
    return "identify_topology_problems"


def route_after_hitl_batch(state: GraphState) -> str:
    """HITL: refresh brief with chosen hypotheses; auto: proceed to solutions."""
    if _hitl_enabled(state):
        return "synthesize_article_brief"
    return "propose_topology_solutions"


def identify_topology_problems(state: GraphState) -> dict:
    """Main PCB topology problem: primary plus 2 secondary."""
    from agent.context import job_context_from_state

    comparison = state.get("comparison")
    oq = state.get("open_questions")
    brief = state.get("article_brief")
    if comparison is None:
        return {"topology_problems": None}

    profiles = _ordered_profiles(state)
    job_context = job_context_from_state(state)
    layout_hints = []
    for p in profiles:
        layout_hints.append(
            f"### {p.part_number}\n"
            f"type: {p.official_function.type}\n"
            f"purpose: {p.official_function.purpose}\n"
            f"key_characteristics:\n"
            + "\n".join(f"  - {x}" for x in p.key_characteristics[:5])
            + "\nconstrains_neighbors:\n"
            + "\n".join(f"  - {x}" for x in p.constrains_neighbors[:3])
            + "\ntypical_drawbacks:\n"
            + "\n".join(f"  - {x}" for x in p.typical_drawbacks[:3])
        )

    synergy = comparison.synergies.primary
    open_primary = None
    if oq and oq.selected is not None:
        open_primary = (
            f"target={oq.selected.target_part}\n"
            f"question={oq.selected.question}\n"
            f"primary_hypothesis={oq.selected.hypotheses.primary}"
        )

    forbidden = ""
    if brief is not None:
        forbidden = (
            "\n\nAlready covered in architecture (do NOT use as primary problem):\n"
            + "\n".join(f"- {x}" for x in brief.architecture_topics_forbidden_in_problem)
            + f"\n\nArchitecture text (do not duplicate):\n{brief.functional_chain}"
        )

    feedback = (state.get("topology_feedback") or "").strip()
    feedback_block = f"\n\nCritic feedback (address it):\n{feedback}" if feedback else ""

    analyst = compare_model.with_structured_output(TopologyProblemSet)
    problems = analyst.invoke(
        [
            {
                "role": "system",
                "content": render("topology.problems.system"),
            },
            {
                "role": "user",
                "content": render(
                    "topology.problems.user",
                    job_context=job_context,
                    components=", ".join(comparison.components),
                    synergy_title=synergy.title,
                    synergy_explanation=synergy.explanation,
                    open_primary=open_primary or "none",
                    layout_hints="\n\n".join(layout_hints),
                    forbidden=forbidden,
                    feedback_block=feedback_block,
                ),
            },
        ]
    )
    return {
        "topology_problems": problems,
        "topology_regen_count": int(state.get("topology_regen_count") or 0) + (
            1 if feedback else 0
        ),
    }


def critique_topology_vs_architecture(state: GraphState) -> dict:
    """Prevent §4 from duplicating §3: ok, secondary swap, or regen."""
    problems = state.get("topology_problems")
    brief = state.get("article_brief")
    if problems is None or brief is None:
        return {"topology_feedback": ""}

    critic = compare_model.with_structured_output(TopologyCritique)
    critique = critic.invoke(
        [
            {
                "role": "system",
                "content": render("topology.critique.system"),
            },
            {
                "role": "user",
                "content": render(
                    "topology.critique.user",
                    functional_chain=brief.functional_chain,
                    forbidden_topics="\n".join(
                        f"- {x}" for x in brief.architecture_topics_forbidden_in_problem
                    ),
                    topology_primary=problems.primary,
                    secondary_0=problems.secondary[0],
                    secondary_1=problems.secondary[1],
                ),
            },
        ]
    )

    if critique.ok:
        return {"topology_feedback": ""}

    if critique.prefer_secondary_index in (0, 1):
        idx = critique.prefer_secondary_index
        new_primary = problems.secondary[idx]
        new_secondary = [
            problems.primary,
            problems.secondary[1 - idx],
        ]
        return {
            "topology_problems": TopologyProblemSet(
                primary=new_primary,
                secondary=new_secondary,
            ),
            "topology_feedback": "",
        }

    return {"topology_feedback": critique.regen_hint or critique.overlap_reason}


def route_after_topology_critique(state: GraphState) -> str:
    feedback = (state.get("topology_feedback") or "").strip()
    if not feedback:
        return "hitl_batch_early_choices"
    if int(state.get("topology_regen_count") or 0) >= MAX_TOPOLOGY_REGENS:
        return "hitl_batch_early_choices"
    return "identify_topology_problems"


def propose_topology_solutions(state: GraphState) -> dict:
    """Three solutions for the main topology problem."""
    from agent.context import job_context_from_state

    problems = state.get("topology_problems")
    comparison = state.get("comparison")
    if problems is None or comparison is None:
        return {"topology_solutions": None}

    profiles = _ordered_profiles(state)
    job_context = job_context_from_state(state)
    brief_lines = "\n".join(
        f"- {p.part_number}: {p.official_function.type} — {p.official_function.purpose}"
        for p in profiles
    )
    oq = state.get("open_questions")
    open_line = "none"
    if oq and oq.selected is not None:
        open_line = oq.selected.hypotheses.primary

    solver = compare_model.with_structured_output(TopologySolutionSet)
    solutions = solver.invoke(
        [
            {
                "role": "system",
                "content": render("topology.solutions.system"),
            },
            {
                "role": "user",
                "content": render(
                    "topology.solutions.user",
                    job_context=job_context,
                    brief_lines=brief_lines,
                    synergy_explanation=comparison.synergies.primary.explanation,
                    open_line=open_line,
                    problem_primary=problems.primary,
                ),
            },
        ]
    )
    return {"topology_solutions": solutions}
