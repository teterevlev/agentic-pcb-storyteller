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
    profiles = _ordered_profiles(state)
    if len(profiles) < 2:
        raise ValueError("Для сопоставления нужно минимум 2 компонента")

    profiles_text = "\n\n".join(_format_profile(p) for p in profiles)
    part_list = ", ".join(p.part_number for p in profiles)

    brainstormer = compare_model.with_structured_output(ComparisonCandidates)
    candidates = brainstormer.invoke(
        [
            {
                "role": "system",
                "content": (
                    "Ты системный архитектор. По профилям сгенерируй кандидатов "
                    "синергий и противоречий.\n\n"
                    "SYNERGIES — только сухая цепочка ролей:\n"
                    "кто кому что передаёт / кто за что отвечает. "
                    "Запрещены эпитеты и реклама: «точные», «мощные», «гибкие», "
                    "перечисление PWM/таймеров/FPU/АЦП как преимуществ. "
                    "Плохо: «STM32 использует аппаратные таймеры и PWM для точных "
                    "тактовых сигналов, необходимых L297». "
                    "Хорошо: «STM32F303 выдаёт управляющие импульсы на L297; "
                    "L297 управляет драйвером шагового двигателя».\n\n"
                    "CONTRADICTIONS — ищи системный конфликт. "
                    "Если в typical_drawbacks одного компонента читается устарелость "
                    "(фиксированная логика, биполярные ключи, слабее современных "
                    "аналогов) рядом с более способным соседом — это сильный "
                    "кандидат legacy_vs_capable и часто лучший primary. "
                    "Не своди primary к мягкому «неиспользуемый потенциал MCU»: "
                    "в фокусе должен быть устаревший/ограничивающий компонент, "
                    "который бросается в глаза в этом наборе.\n"
                    "capability_underuse допустим как secondary или как следствие, "
                    "но не подменяй им главный конфликт, если устарелость ясна.\n\n"
                    "Не считай противоречием complementary stages одной цепочки.\n"
                    "Не предлагай слабые тезисы: охлаждение, EMI, разъёмы, «есть SPI».\n"
                    "Все title и explanation — строго по-русски."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Компоненты: {part_list}\n\n{profiles_text}\n\n"
                    "Сгенерируй 3–6 synergy_candidates (сухие цепочки ролей) "
                    "и 3–6 contradiction_candidates. "
                    "Если в drawbacks читается устарелость — включи legacy_vs_capable. "
                    "Ответ только на русском."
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
                "content": (
                    "Выбери финальные synergies и одно contradiction из кандидатов.\n\n"
                    "Кандидаты отсортированы: сверху сильнее.\n\n"
                    "contradiction:\n"
                    "- title: коротко зафиксируй странность набора "
                    "(устаревший/ограничивающий компонент в фокусе, если он есть);\n"
                    "- intent_hypotheses: ровно 3 ГИПОТЕЗЫ О ЦЕЛИ объединения "
                    "(primary + 2 secondary).\n\n"
                    "intent_hypotheses — это ответ на вопрос: "
                    "«какую цель преследовали, собирая компоненты таким странным образом?»\n"
                    "Нужны гипотезы намерения проектировщика / продукта, например:\n"
                    "- сохранить совместимость со старым модулем/каскадом/прошивкой;\n"
                    "- быстрый прототип на готовом L297 вместо своей логики шаговика;\n"
                    "- разгрузить MCU: шаговик отдан внешнему контроллеру;\n"
                    "- складские/ценовые/сертификационные ограничения;\n"
                    "- эволюция платы: новый MCU поверх старой силовой части.\n\n"
                    "ЗАПРЕЩЕНО выдавать за intent_hypotheses последствия конфликта:\n"
                    "- «ограничит гибкость»\n"
                    "- «недоиспользует потенциал MCU»\n"
                    "- «снизит производительность»\n"
                    "- любые «что будет плохо из-за этого»\n"
                    "Это не последствия, а зачем так сделали.\n\n"
                    "Не делай title «неиспользуемый потенциал MCU», "
                    "если устарелость соседа уже видна.\n"
                    "Не бери complementary stages (логика vs сила) как конфликт.\n\n"
                    "synergies.primary и secondary:\n"
                    "- сухая констатация цепочки ролей;\n"
                    "- без эпитетов, без PWM/таймеров/«точных сигналов»;\n"
                    "- эталон: «STM32F303 даёт управляющие импульсы на L297; "
                    "L297 управляет драйвером шагового двигателя».\n"
                    "(secondary для внутреннего отбора; в отчёт пойдёт primary.)\n\n"
                    "Только русский."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Компоненты: {part_list}\n\n"
                    "Синергии-кандидаты (сильнее сверху):\n"
                    f"{_format_candidates(synergy_sorted)}\n\n"
                    "Противоречия-кандидаты (сильнее сверху):\n"
                    f"{_format_candidates(contradiction_sorted)}\n\n"
                    "Верни synergies (primary+2 secondary) и contradiction "
                    "(title + intent_hypotheses.primary + 2 secondary). "
                    "Synergy — сухо. "
                    "Contradiction hypotheses — зачем так объединили, не последствия."
                ),
            },
        ]
    )
    comparison.components = [p.part_number for p in profiles]
    return {"comparison": comparison}

