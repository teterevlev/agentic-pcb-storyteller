"""Final markdown report."""

from __future__ import annotations

from agent.models import GraphState

def build_report(state: GraphState) -> dict:
    """Final pipeline report plus article."""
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
                f"**Primary intent hypothesis:** {h.primary}",
                "",
                "**Secondary intent hypotheses:**",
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
                    f"**Component:** {q.target_part}",
                    f"**Question:** {q.question}",
                    "",
                    f"**Primary hypothesis:** {q.hypotheses.primary}",
                    "",
                    "**Secondary hypotheses:**",
                    *[f"- {x}" for x in q.hypotheses.secondary],
                    "",
                ]
            )
        else:
            lines.extend(
                [
                    "No strong open question found (quality below threshold).",
                    "",
                ]
            )

    brief = state.get("article_brief")
    if brief is not None:
        lines.extend(
            [
                "# Article brief",
                "",
                f"**Project:** {brief.project_name}",
                f"**Task:** {brief.engineering_task}",
                f"**Device:** {brief.device_name}",
                f"**Purpose:** {brief.device_purpose}",
                f"**Controlled object:** {brief.controlled_object}",
                "",
                f"**Architecture (text):** {brief.functional_chain}",
                "",
            ]
        )

    tp = state.get("topology_problems")
    if tp is not None:
        lines.extend(
            [
                "# Topology problem",
                "",
                f"**Primary:** {tp.primary}",
                "",
                "**Secondary:**",
                *[f"- {x}" for x in tp.secondary],
                "",
            ]
        )

    ts = state.get("topology_solutions")
    if ts is not None:
        lines.extend(
            [
                "# Topology solutions (for primary problem)",
                "",
                f"**Primary solution:** {ts.primary}",
                "",
                "**Secondary solutions:**",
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

