"""Compare profiles: synergies and contradictions."""

from __future__ import annotations

from agent.llm import compare_model
from agent.models import (
    CandidateInsight,
    ComparisonCandidates,
    ComparisonResult,
    ContradictionPrimary,
    GraphState,
    PointBundle,
)
from agent.research import _format_profile, _ordered_profiles

def _format_candidates(items: list[CandidateInsight]) -> str:
    blocks = []
    for i, c in enumerate(items, 1):
        blocks.append(
            f"{i}. [{c.systemic_strength}/5] ({c.interaction_type}) {c.title}\n"
            f"   parts: {', '.join(c.involved_parts)}\n"
            f"   {c.explanation}"
        )
    return "\n".join(blocks)


def _insight_blob(bundle: PointBundle) -> str:
    parts = [
        f"PRIMARY: {bundle.primary.title}\n{bundle.primary.explanation}",
    ]
    for i, s in enumerate(bundle.secondary, 1):
        parts.append(f"SECONDARY {i}: {s.title}\n{s.explanation}")
    return "\n\n".join(parts)


def _contradiction_blob(c: ContradictionPrimary) -> str:
    return (
        f"TITLE: {c.title}\n"
        f"INTENT PRIMARY: {c.intent_hypotheses.primary}\n"
        f"INTENT SECONDARY 1: {c.intent_hypotheses.secondary[0]}\n"
        f"INTENT SECONDARY 2: {c.intent_hypotheses.secondary[1]}"
    )


def _parts_mentioned_in_text(text: str, part_numbers: list[str]) -> set[str]:
    mentioned: set[str] = set()
    upper = text.upper()
    for pn in part_numbers:
        if pn.upper() in upper:
            mentioned.add(pn)
    return mentioned


def _contradiction_touched_parts(comparison: ComparisonResult) -> set[str]:
    text = _contradiction_blob(comparison.contradiction)
    return _parts_mentioned_in_text(text, comparison.components)


def compare_profiles(state: GraphState) -> dict:
    from agent.context import job_context_from_state
    from agent.prompts import render

    profiles = _ordered_profiles(state)
    if len(profiles) < 2:
        raise ValueError("At least 2 components required for comparison")

    profiles_text = "\n\n".join(_format_profile(p) for p in profiles)
    part_list = ", ".join(p.part_number for p in profiles)
    job_context = job_context_from_state(state)

    brainstormer = compare_model.with_structured_output(ComparisonCandidates)
    candidates = brainstormer.invoke(
        [
            {
                "role": "system",
                "content": render("compare.brainstorm.system"),
            },
            {
                "role": "user",
                "content": render(
                    "compare.brainstorm.user",
                    job_context=job_context,
                    part_list=part_list,
                    profiles_text=profiles_text,
                ),
            },
        ]
    )

    contradiction_sorted = sorted(
        candidates.contradiction_candidates,
        key=lambda c: (
            2 if c.interaction_type == "legacy_vs_capable" else 0,
            1
            if c.interaction_type
            in {
                "capability_underuse",
                "efficiency_mismatch",
                "constraint_vs_strength",
            }
            else 0,
            c.systemic_strength,
        ),
        reverse=True,
    )
    synergy_sorted = sorted(
        candidates.synergy_candidates,
        key=lambda c: (
            1 if c.interaction_type == "complementary_roles" else 0,
            c.systemic_strength,
        ),
        reverse=True,
    )

    selector = compare_model.with_structured_output(ComparisonResult)
    comparison = selector.invoke(
        [
            {
                "role": "system",
                "content": render("compare.select.system"),
            },
            {
                "role": "user",
                "content": render(
                    "compare.select.user",
                    job_context=job_context,
                    part_list=part_list,
                    synergy_candidates=_format_candidates(synergy_sorted),
                    contradiction_candidates=_format_candidates(contradiction_sorted),
                ),
            },
        ]
    )
    comparison.components = [p.part_number for p in profiles]
    return {"comparison": comparison}

