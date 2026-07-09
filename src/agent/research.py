"""Research: normalize BOM and profile components."""

from __future__ import annotations

import re

from langgraph.types import Overwrite, Send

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
            'Нужен непустой список part_numbers, например: ["L297", "L298", "STM32F303"]'
        )
    return {
        "part_numbers": cleaned,
        "project_hint": (state.get("project_hint") or "").strip(),
        "task_hint": (state.get("task_hint") or "").strip(),
        "device_hint": (state.get("device_hint") or "").strip(),
        "object_hint": (state.get("object_hint") or "").strip(),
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
    return [
        Send("research_component", {"part_number": pn})
        for pn in state["part_numbers"]
    ]


def research_component(state: ResearchState) -> dict:
    part_number = state["part_number"]
    researcher = research_model.with_structured_output(ComponentProfile)
    profile = researcher.invoke(
        [
            {
                "role": "system",
                "content": (
                    "Ты старший инженер-электронщик. "
                    "Собери точный типовой профиль компонента для системного анализа BOM.\n\n"
                    "Критично различай уровни:\n"
                    "- логический контроллер / транслятор;\n"
                    "- силовой каскад / H-bridge;\n"
                    "- MCU / SoC;\n"
                    "- изолятор, сенсор, регулятор и т.д.\n"
                    "Не называй силовой мост «драйвером шаговика», если он только коммутирует ток. "
                    "Не называй логический контроллер силовым каскадом.\n\n"
                    "В purpose обязательно сохраняй конкретный класс применения/"
                    "интерфейса, если он типовой для компонента "
                    "(RS-485, USB, CAN, STEP/DIR, и т.п.). "
                    "Запрещены размытые формулировки вроде "
                    "«развязка между различными частями системы» без указания "
                    "типового интерфейса/домена.\n\n"
                    "В typical_drawbacks обязательно сравни с актуальными альтернативами "
                    "того же назначения. Если компонент устарел — это должно быть "
                    "прямо сказано через свойства: фиксированная/жёсткая логика, "
                    "устаревшая топология, биполярные ключи, нет функций современных "
                    "аналогов, хуже по гибкости/эффективности. "
                    "Не заводи отдельных меток «год», «эра», «1990-е».\n\n"
                    "Поля absorbs / enables / constrains / makes_less_valuable "
                    "нужны для поиска взаимодействий.\n"
                    "Пиши по-русски, предметно, по общеизвестным datasheet-фактам."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Part number: {part_number}\n\n"
                    "Заполни профиль.\n\n"
                    "Особенно важно:\n"
                    "- purpose: конкретный интерфейс/домен применения, "
                    "не общая вода;\n"
                    "- typical_drawbacks: если относительно современных аналогов "
                    "компонент устарел — отрази это свойствами, без даты/эры;\n"
                    "- absorbs_responsibilities / makes_less_valuable / constrains_neighbors.\n\n"
                    "Если это MCU с богатой периферией — укажи, какие контуры он "
                    "способен вести сам и когда периферия становится избыточной.\n"
                    "Если это специализированный контроллер/драйвер — укажи, "
                    "какие решения он забирает у MCU и какую гибкость отнимает."
                ),
            },
        ]
    )
    profile.part_number = part_number
    return {"profiles": [profile]}

