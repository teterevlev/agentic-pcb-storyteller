"""Final markdown report."""

from __future__ import annotations

from agent.models import GraphState

def build_report(state: GraphState) -> dict:
    """Итоговый отчёт пайплайна + статья."""
    lines: list[str] = []

    c = state["comparison"]
    if c is not None:
        s = c.synergies.primary
        h = c.contradiction.intent_hypotheses
        lines.extend(
            [
                "# Synergy",
                "",
                f"**{s.title}**",
                s.explanation.strip(),
                "",
                "# Contradiction",
                "",
                f"**{c.contradiction.title}**",
                "",
                f"**Основная гипотеза цели:** {h.primary}",
                "",
                "**Дополнительные гипотезы цели:**",
                *[f"- {x}" for x in h.secondary],
                "",
            ]
        )

    oq = state.get("open_questions")
    if oq is not None:
        lines.extend(["# Open question", ""])
        if oq.selected is not None:
            q = oq.selected
            lines.extend(
                [
                    f"**Компонент:** {q.target_part}",
                    f"**Вопрос:** {q.question}",
                    "",
                    f"**Основная гипотеза:** {q.hypotheses.primary}",
                    "",
                    "**Дополнительные гипотезы:**",
                    *[f"- {x}" for x in q.hypotheses.secondary],
                    "",
                ]
            )
        else:
            lines.extend(
                [
                    "Сильного открытого вопроса не найдено (качество ниже порога).",
                    "",
                ]
            )

    brief = state.get("article_brief")
    if brief is not None:
        lines.extend(
            [
                "# Article brief",
                "",
                f"**Проект:** {brief.project_name}",
                f"**Задача:** {brief.engineering_task}",
                f"**Устройство:** {brief.device_name}",
                f"**Назначение:** {brief.device_purpose}",
                f"**Объект:** {brief.controlled_object}",
                "",
                f"**Архитектура (текст):** {brief.functional_chain}",
                "",
            ]
        )

    tp = state.get("topology_problems")
    if tp is not None:
        lines.extend(
            [
                "# Topology problem",
                "",
                f"**Основная:** {tp.primary}",
                "",
                "**Дополнительные:**",
                *[f"- {x}" for x in tp.secondary],
                "",
            ]
        )

    ts = state.get("topology_solutions")
    if ts is not None:
        lines.extend(
            [
                "# Topology solutions (для основной проблемы)",
                "",
                f"**Основное решение:** {ts.primary}",
                "",
                "**Дополнительные решения:**",
                *[f"- {x}" for x in ts.secondary],
                "",
            ]
        )

    article = state.get("article")
    if article is not None:
        lines.extend(
            [
                "# Article",
                "",
                article.full_text.strip(),
            ]
        )

    return {"report": "\n".join(lines).strip() + "\n"}

