"""Research: normalize BOM and profile components."""

from __future__ import annotations

import re

from langgraph.types import Overwrite, Send

from agent.i18n import normalize_output_lang, set_output_lang
from agent.llm import research_model
from agent.models import ComponentProfile, GraphState, ResearchState

def _ordered_profiles(state: GraphState) -> list[ComponentProfile]:
    order = {pn: i for i, pn in enumerate(state["part_numbers"])}
    return sorted(state["profiles"], key=lambda p: order.get(p.part_number, 10**9))


def _format_profile(p: ComponentProfile) -> str:
    return (
        f"### {p.part_number}\n"
        f"type: {p.official_function.type}\n"
        f"purpose: {p.official_function.purpose}\n"
        f"typical_selection_reasons:\n"
        + "\n".join(f"  - {x}" for x in p.typical_selection_reasons)
        + "\nkey_characteristics:\n"
        + "\n".join(f"  - {x}" for x in p.key_characteristics)
        + "\ntypical_drawbacks:\n"
        + "\n".join(f"  - {x}" for x in p.typical_drawbacks)
        + "\nabsorbs_responsibilities:\n"
        + "\n".join(f"  - {x}" for x in p.absorbs_responsibilities)
        + "\nenables_neighbors:\n"
        + "\n".join(f"  - {x}" for x in p.enables_neighbors)
        + "\nconstrains_neighbors:\n"
        + "\n".join(f"  - {x}" for x in p.constrains_neighbors)
        + "\nmakes_less_valuable:\n"
        + "\n".join(f"  - {x}" for x in p.makes_less_valuable)
    )


def normalize_part_numbers(state: GraphState) -> dict:
    raw = state.get("part_numbers") or []
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw:
        pn = re.sub(r"\s+", "", str(item).strip().upper())
        if pn and pn not in seen:
            seen.add(pn)
            cleaned.append(pn)
    if not cleaned:
        raise ValueError(
            'Non-empty part_numbers list required, e.g.: ["L297", "L298", "STM32F303"]'
        )
    lang = normalize_output_lang(state.get("output_lang"))
    set_output_lang(lang)
    return {
        "part_numbers": cleaned,
        "project_hint": (state.get("project_hint") or "").strip(),
        "task_hint": (state.get("task_hint") or "").strip(),
        "device_hint": (state.get("device_hint") or "").strip(),
        "object_hint": (state.get("object_hint") or "").strip(),
        "output_lang": lang,
        "profiles": Overwrite([]),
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


def fan_out_research(state: GraphState) -> list[Send]:
    lang = normalize_output_lang(state.get("output_lang"))
    set_output_lang(lang)
    return [
        Send("research_component", {"part_number": pn, "output_lang": lang})
        for pn in state["part_numbers"]
    ]


def research_component(state: ResearchState) -> dict:
    part_number = state["part_number"]
    lang = normalize_output_lang(state.get("output_lang"))
    set_output_lang(lang)
    from agent.prompts import render

    researcher = research_model.with_structured_output(ComponentProfile)
    profile = researcher.invoke(
        [
            {
                "role": "system",
                "content": render("research.system", output_lang=lang),
            },
            {
                "role": "user",
                "content": render(
                    "research.user", part_number=part_number, output_lang=lang
                ),
            },
        ]
    )
    profile.part_number = part_number
    return {"profiles": [profile]}

