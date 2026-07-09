"""Topology problems, critique, solutions."""

from __future__ import annotations

from agent.hitl_logic import _hitl_enabled
from agent.llm import MAX_TOPOLOGY_REGENS, WRITING_STYLE, compare_model
from agent.models import GraphState, TopologyCritique, TopologyProblemSet, TopologySolutionSet
from agent.research import _ordered_profiles

def route_after_article_brief(state: GraphState) -> str:
    """После первого брифа — топология; после HITL 1–3 — сразу solutions."""
    if state.get("hitl_early_applied"):
        return "propose_topology_solutions"
    return "identify_topology_problems"


def route_after_hitl_batch(state: GraphState) -> str:
    """HITL: обновить бриф выбранными гипотезами; auto: сразу к solutions."""
    if _hitl_enabled(state):
        return "synthesize_article_brief"
    return "propose_topology_solutions"


def identify_topology_problems(state: GraphState) -> dict:
    """Главная техническая проблема топологии платы: primary + 2 secondary."""
    comparison = state.get("comparison")
    oq = state.get("open_questions")
    brief = state.get("article_brief")
    if comparison is None:
        return {"topology_problems": None}

    profiles = _ordered_profiles(state)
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
            "Уже описано в архитектуре (НЕ делать primary problem):\n"
            + "\n".join(f"- {x}" for x in brief.architecture_topics_forbidden_in_problem)
            + f"\n\nАрхитектурный текст (не дублировать):\n{brief.functional_chain}"
        )

    feedback = (state.get("topology_feedback") or "").strip()
    feedback_block = f"\n\nЗамечание критика (учти):\n{feedback}" if feedback else ""

    analyst = compare_model.with_structured_output(TopologyProblemSet)
    problems = analyst.invoke(
        [
            {
                "role": "system",
                "content": (
                    "Ты инженер по разводке печатных плат. "
                    "Сформулируй технические проблемы топологии / компоновки платы.\n\n"
                    f"{WRITING_STYLE}\n\n"
                    "Нужно: 1 основная проблема + 2 дополнительные.\n"
                    "Только формулировки проблем — без решений и без рекомендаций.\n\n"
                    "Главный вход — два факта:\n"
                    "1) Synergy: как компоненты связаны по ролям;\n"
                    "2) Open question primary hypothesis: какой ещё домен/"
                    "интерфейс присутствует на той же плате.\n"
                    "Primary обязан следовать из их ОДНОВРЕМЕННОГО присутствия "
                    "на одной плате.\n"
                    "Предпочитай язык функциональных узлов и топологии "
                    "(зоны, трассы, размещение, тепло, изоляция доменов), "
                    "а не пересказ «какой чип за что отвечает».\n"
                    "Не выдумывай компоненты вне списка. Пиши по-русски."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Компоненты: {', '.join(comparison.components)}\n\n"
                    f"## Synergy (primary)\n"
                    f"{synergy.title}\n{synergy.explanation}\n\n"
                    f"## Open question primary hypothesis\n"
                    f"{open_primary or 'нет'}\n\n"
                    f"## Component research (optional background)\n"
                    + "\n\n".join(layout_hints)
                    + (f"\n\n{forbidden}" if forbidden else "")
                    + feedback_block
                    + "\n\nСформулируй topology problems: primary + 2 secondary."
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
    """Не даёт §4 дублировать §3: либо ок, либо secondary, либо regen."""
    problems = state.get("topology_problems")
    brief = state.get("article_brief")
    if problems is None or brief is None:
        return {"topology_feedback": ""}

    critic = compare_model.with_structured_output(TopologyCritique)
    critique = critic.invoke(
        [
            {
                "role": "system",
                "content": (
                    "Ты критик структуры инженерного текста.\n"
                    "Проверь, не дублирует ли topology problem.primary "
                    "описание архитектуры (functional_chain / forbidden topics).\n\n"
                    "Дубль = пересказ «кто чем управляет / какой чип зачем» "
                    "вместо новой инженерной боли компоновки/трассировки/зон.\n"
                    "Если primary дубль, но secondary[i] лучше — "
                    "prefer_secondary_index = i.\n"
                    "Если оба secondary тоже слабые — prefer_secondary_index=null "
                    "и regen_hint: куда сместить фокус.\n"
                    "ok=true только если primary genuinely про топологию и "
                    "не повторяет архитектуру."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Архитектура (functional_chain):\n{brief.functional_chain}\n\n"
                    "Forbidden topics:\n"
                    + "\n".join(
                        f"- {x}" for x in brief.architecture_topics_forbidden_in_problem
                    )
                    + f"\n\nTopology primary:\n{problems.primary}\n"
                    f"Secondary 0:\n{problems.secondary[0]}\n"
                    f"Secondary 1:\n{problems.secondary[1]}"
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
    """Три решения для основной топологической проблемы."""
    problems = state.get("topology_problems")
    comparison = state.get("comparison")
    if problems is None or comparison is None:
        return {"topology_solutions": None}

    profiles = _ordered_profiles(state)
    brief_lines = "\n".join(
        f"- {p.part_number}: {p.official_function.type} — {p.official_function.purpose}"
        for p in profiles
    )
    oq = state.get("open_questions")
    open_line = "нет"
    if oq and oq.selected is not None:
        open_line = oq.selected.hypotheses.primary

    solver = compare_model.with_structured_output(TopologySolutionSet)
    solutions = solver.invoke(
        [
            {
                "role": "system",
                "content": (
                    "Ты инженер по разводке печатных плат. "
                    "Для ОДНОЙ основной топологической проблемы предложи "
                    "три ВАРИАНТА решения: primary + 2 secondary.\n\n"
                    f"{WRITING_STYLE}\n\n"
                    "Важно:\n"
                    "- primary — один цельный основной подход (1–2 предложения), "
                    "не перечисление трёх разных мер;\n"
                    "- secondary — два альтернативных подхода, а не дополнения "
                    "к primary;\n"
                    "- не повторяй формулировку проблемы;\n"
                    "- решай только primary problem.\n"
                    "Пиши по-русски, конкретно."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Компоненты:\n{brief_lines}\n\n"
                    f"Synergy: {comparison.synergies.primary.explanation}\n"
                    f"Open question hypothesis: {open_line}\n\n"
                    f"Основная топологическая проблема:\n{problems.primary}\n\n"
                    "Верни primary (один основной подход) и 2 secondary "
                    "(альтернативы)."
                ),
            },
        ]
    )
    return {"topology_solutions": solutions}

