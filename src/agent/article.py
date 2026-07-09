"""Article brief and draft generation."""

from __future__ import annotations

import re

from agent.llm import WRITING_STYLE, article_model
from agent.models import ArticleBrief, ArticleDraft, GraphState
from agent.research import _ordered_profiles

def synthesize_article_brief(state: GraphState) -> dict:
    """Досбор контекста для статьи: §1 + связка архитектуры без боли."""
    comparison = state.get("comparison")
    if comparison is None:
        return {"article_brief": None}

    profiles = _ordered_profiles(state)
    profiles_brief = "\n".join(
        f"- {p.part_number}: {p.official_function.type} — {p.official_function.purpose}"
        for p in profiles
    )
    oq = state.get("open_questions")
    open_block = "нет"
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
                "content": (
                    "Ты технический редактор инженерных описаний устройств.\n"
                    f"{WRITING_STYLE}\n\n"
                    "Собери бриф статьи по компонентам и уже найденным выводам.\n"
                    "Если даны project/task/device/object hints — используй их как есть "
                    "или слегка отшлифуй, не противореча.\n"
                    "Если hints пусты — аккуратно выведи правдоподобный контекст "
                    "из ролей компонентов (без фантазийной экзотики).\n\n"
                    "functional_chain: 2–3 обычных предложения по Synergy + "
                    "open-question hypothesis. Без боли, конфликтов, «проблем». "
                    "Чуть живее сухого synergy, но без воды. "
                    "НЕ включай формулировку самого вопроса и слова "
                    "«вопрос/гипотеза» — только утверждения об устройстве.\n"
                    "architecture_* поля — из contradiction intent "
                    "(решение / причина / ограничение), один основной сюжет.\n"
                    "architecture_topics_forbidden_in_problem — список тем, "
                    "которые уже сказаны в functional_chain/architecture и "
                    "поэтому нельзя повторять как «главную проблему»."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Hints:\n"
                    f"- project: {hints['project_hint'] or '—'}\n"
                    f"- task: {hints['task_hint'] or '—'}\n"
                    f"- device: {hints['device_hint'] or '—'}\n"
                    f"- object: {hints['object_hint'] or '—'}\n\n"
                    f"Components:\n{profiles_brief}\n\n"
                    f"Synergy: {comparison.synergies.primary.title}\n"
                    f"{comparison.synergies.primary.explanation}\n\n"
                    f"Contradiction: {comparison.contradiction.title}\n"
                    f"intent primary: {comparison.contradiction.intent_hypotheses.primary}\n"
                    f"intent secondary: "
                    f"{'; '.join(comparison.contradiction.intent_hypotheses.secondary)}\n\n"
                    f"Open question:\n{open_block}\n\n"
                    "Собери ArticleBrief."
                ),
            },
        ]
    )
    return {"article_brief": brief}


def _compose_article_full_text(article: ArticleDraft) -> str:
    """Склеивает статью без названий разделов."""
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
            # если после вырезания осталась строчная — ок
            break
    return t.strip()


def generate_article(state: GraphState) -> dict:
    """Генерирует статью: §1–§3 + объединённый отчёт проблема/решение."""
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
                "content": (
                    "Ты пишешь короткий инженерный текст о разработанном устройстве.\n"
                    f"{WRITING_STYLE}\n\n"
                    "Опирайся на структуры полей, не на чужие эталонные статьи.\n\n"
                    "§1 section_what — ОДНО ёмкое предложение по схеме:\n"
                    "В рамках [проекта] по [задаче] было разработано [устройство] "
                    "для [назначения] [объекта управления]. "
                    "Не раздувай в два слабых предложения.\n\n"
                    "§2 section_why_architecture — один абзац: "
                    "[решение] + [причина] + [ограничение].\n\n"
                    "§3 section_architecture — 2–3 обычных предложения из "
                    "functional_chain, без боли и конфликтов.\n\n"
                    "section_problem_solution — ОБЪЕДИНИ проблему и решение "
                    "в один отчётный абзац (1–3 предложения).\n"
                    "Форма: «Чтобы [риск/цель из проблемы], [сделано из "
                    "topology_solution_primary].» "
                    "Это отчёт о сделанном, не ТЗ: "
                    "«размещены», «использованы», не «должна», «необходимо», "
                    "«следует учитывать».\n"
                    "Используй ТОЛЬКО topology_solution_primary. "
                    "Secondary-решения в текст НЕ включать.\n"
                    "Запрещены вводные: «Главная проблема заключается…», "
                    "«Для решения проблемы…», «Было принято решение…».\n\n"
                    "В section_* и full_text НЕ пиши названия разделов. "
                    "full_text = title, пустая строка, затем абзацы §1, §2, §3, "
                    "section_problem_solution."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"project_name: {brief.project_name}\n"
                    f"engineering_task: {brief.engineering_task}\n"
                    f"device_name: {brief.device_name}\n"
                    f"device_purpose: {brief.device_purpose}\n"
                    f"controlled_object: {brief.controlled_object}\n"
                    f"architecture_decision: {brief.architecture_decision}\n"
                    f"architecture_reason: {brief.architecture_reason}\n"
                    f"architecture_constraint: {brief.architecture_constraint}\n"
                    f"functional_chain:\n{brief.functional_chain}\n\n"
                    f"topology_problem_primary:\n{problems.primary}\n\n"
                    f"topology_solution_primary (ЕДИНСТВЕННОЕ решение для текста):\n"
                    f"{solutions.primary}\n\n"
                    "Внимание: secondary solutions ниже только для справки, "
                    "в статью их НЕ включать:\n"
                    f"- {solutions.secondary[0]}\n"
                    f"- {solutions.secondary[1]}\n\n"
                    "Собери ArticleDraft по правилам."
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

