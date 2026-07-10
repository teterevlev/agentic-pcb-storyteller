"""Article brief and draft generation."""

from __future__ import annotations

import re

from agent.llm import article_model
from agent.models import ArticleBrief, ArticleDraft, GraphState
from agent.prompts import render
from agent.research import _ordered_profiles

def synthesize_article_brief(state: GraphState) -> dict:
    """Assemble article context: §1 plus architecture linkage without pain points."""
    comparison = state.get("comparison")
    if comparison is None:
        return {"article_brief": None}

    profiles = _ordered_profiles(state)
    profiles_brief = "\n".join(
        f"- {p.part_number}: {p.official_function.type} — {p.official_function.purpose}"
        for p in profiles
    )
    oq = state.get("open_questions")
    open_block = "none"
    if oq and oq.selected is not None:
        open_block = (
            f"target={oq.selected.target_part}\n"
            f"question={oq.selected.question}\n"
            f"hypothesis={oq.selected.hypotheses.primary}"
        )

    hints = {
        "project_hint": state.get("project_hint") or "",
        "task_hint": state.get("task_hint") or "",
        "device_hint": state.get("device_hint") or "",
        "object_hint": state.get("object_hint") or "",
    }

    synthesizer = article_model.with_structured_output(ArticleBrief)
    brief = synthesizer.invoke(
        [
            {
                "role": "system",
                "content": render("article.brief.system"),
            },
            {
                "role": "user",
                "content": render(
                    "article.brief.user",
                    project_hint=hints["project_hint"] or "—",
                    task_hint=hints["task_hint"] or "—",
                    device_hint=hints["device_hint"] or "—",
                    object_hint=hints["object_hint"] or "—",
                    profiles_brief=profiles_brief,
                    synergy_title=comparison.synergies.primary.title,
                    synergy_explanation=comparison.synergies.primary.explanation,
                    contradiction_title=comparison.contradiction.title,
                    intent_primary=comparison.contradiction.intent_hypotheses.primary,
                    intent_secondary="; ".join(
                        comparison.contradiction.intent_hypotheses.secondary
                    ),
                    open_block=open_block,
                ),
            },
        ]
    )
    return {"article_brief": brief}


def _compose_article_full_text(article: ArticleDraft) -> str:
    """Concatenate article sections without section headings."""
    parts = [
        article.title.strip(),
        "",
        article.section_what.strip(),
        "",
        article.section_why_architecture.strip(),
        "",
        article.section_architecture.strip(),
        "",
        article.section_problem_solution.strip(),
    ]
    return "\n".join(parts).strip() + "\n"


_SECTION_HEADER_RE = re.compile(
    r"^\s*(разработка\b.*|обоснование архитектуры|архитектура "
    r"(системы|устройства)|главная инженерная проблема|инженерное решение)\s*$",
    re.IGNORECASE,
)


def _strip_meta_openers(text: str, openers: tuple[str, ...]) -> str:
    t = text.strip()
    low = t.lower()
    for opener in openers:
        if low.startswith(opener.lower()):
            t = t[len(opener) :].lstrip(" :—-")
            # lowercase remainder after stripping is acceptable
            break
    return t.strip()


def generate_article(state: GraphState) -> dict:
    """Generate article: §1–§3 plus combined problem/solution section."""
    brief = state.get("article_brief")
    problems = state.get("topology_problems")
    solutions = state.get("topology_solutions")
    if brief is None or problems is None or solutions is None:
        return {"article": None}

    writer = article_model.with_structured_output(ArticleDraft)
    article = writer.invoke(
        [
            {
                "role": "system",
                "content": render("article.draft.system"),
            },
            {
                "role": "user",
                "content": render(
                    "article.draft.user",
                    project_name=brief.project_name,
                    engineering_task=brief.engineering_task,
                    device_name=brief.device_name,
                    device_purpose=brief.device_purpose,
                    controlled_object=brief.controlled_object,
                    architecture_decision=brief.architecture_decision,
                    architecture_reason=brief.architecture_reason,
                    architecture_constraint=brief.architecture_constraint,
                    functional_chain=brief.functional_chain,
                    topology_problem_primary=problems.primary,
                    topology_solution_primary=solutions.primary,
                    solution_secondary_0=solutions.secondary[0],
                    solution_secondary_1=solutions.secondary[1],
                ),
            },
        ]
    )

    article.section_problem_solution = _strip_meta_openers(
        article.section_problem_solution,
        (
            "Главная инженерная проблема заключается в",
            "Главная инженерная проблема заключается в том, что",
            "Основная инженерная проблема заключается в",
            "Основной инженерной проблемой стало",
            "Основной инженерной проблемой в проекте стал",
            "Главной инженерной проблемой стало",
            "Для решения проблемы",
            "Для решения данной проблемы",
            "Для решения этой проблемы",
            "Чтобы решить эту проблему",
            "Чтобы решить проблему",
            "Было принято решение",
            "В качестве решения",
        ),
    )
    if article.section_problem_solution.lower().startswith("том, что"):
        article.section_problem_solution = article.section_problem_solution[8:].lstrip()
    if (
        article.section_problem_solution
        and article.section_problem_solution[0].islower()
    ):
        article.section_problem_solution = (
            article.section_problem_solution[0].upper()
            + article.section_problem_solution[1:]
        )

    cleaned_sections = []
    for sec in (
        article.section_what,
        article.section_why_architecture,
        article.section_architecture,
        article.section_problem_solution,
    ):
        lines = [
            ln
            for ln in sec.splitlines()
            if ln.strip() and not _SECTION_HEADER_RE.match(ln.strip())
        ]
        cleaned_sections.append("\n".join(lines).strip())
    (
        article.section_what,
        article.section_why_architecture,
        article.section_architecture,
        article.section_problem_solution,
    ) = cleaned_sections

    article.full_text = _compose_article_full_text(article)
    return {"article": article}

