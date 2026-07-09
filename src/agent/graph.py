"""Двухагентный граф: профилирование, сопоставление и открытые вопросы."""

from __future__ import annotations

import operator
import os
import re
from typing import Annotated, NotRequired

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.types import Overwrite, Send, interrupt
from pydantic import BaseModel, Field
from typing_extensions import TypedDict

load_dotenv()

# Для точных type/role профилей мини-модели часто путают уровни (логика vs сила).
research_model = ChatOpenAI(
    model=os.getenv(
        "OPENAI_RESEARCH_MODEL",
        os.getenv("OPENAI_COMPARE_MODEL", os.getenv("OPENAI_MODEL", "gpt-4o")),
    ),
    temperature=0,
)

compare_model = ChatOpenAI(
    model=os.getenv("OPENAI_COMPARE_MODEL", os.getenv("OPENAI_MODEL", "gpt-4o")),
    temperature=0.2,
)

probe_model = ChatOpenAI(
    model=os.getenv(
        "OPENAI_PROBE_MODEL",
        os.getenv("OPENAI_COMPARE_MODEL", os.getenv("OPENAI_MODEL", "gpt-4o")),
    ),
    temperature=0.1,
)

article_model = ChatOpenAI(
    model=os.getenv(
        "OPENAI_ARTICLE_MODEL",
        os.getenv("OPENAI_COMPARE_MODEL", os.getenv("OPENAI_MODEL", "gpt-4o")),
    ),
    temperature=0.3,
)

MIN_QUESTION_QUALITY = int(os.getenv("MIN_QUESTION_QUALITY", "4"))
MAX_TOPOLOGY_REGENS = int(os.getenv("MAX_TOPOLOGY_REGENS", "2"))

WRITING_STYLE = (
    "Глобальный стиль: минимум воды, ёмкие предложения, без маркетинга и без "
    "канцелярских оборотов вроде «критически важно», «высокая надёжность», "
    "«обеспечивая безопасность и стабильность». "
    "Не пиши два коротких предложения там, где хватает одного. "
    "Обычный повествовательный язык, без мета-вводных."
)


# --- схемы данных ---


class OfficialFunction(BaseModel):
    """Официальная функция компонента."""

    type: str = Field(
        description=(
            "Точный тип компонента. Не путай уровни: "
            "контроллер логики ≠ силовой каскад ≠ MCU. "
            "Пример: «контроллер шагового двигателя (логика/транслятор)», "
            "«сдвоенный полный мост / силовой драйвер», "
            "«32-разрядный микроконтроллер ARM Cortex-M4»."
        )
    )
    purpose: str = Field(
        description=(
            "Типовое назначение / роль в системе. "
            "Обязательно укажи конкретный класс применения или интерфейса, "
            "если он характерен для компонента "
            "(например RS-485, USB, Ethernet, STEP/DIR шаговика, "
            "шина питания 12В), а не общую фразу вроде "
            "«между различными частями системы»."
        )
    )


class ComponentProfile(BaseModel):
    """Профиль одного электронного компонента."""

    part_number: str
    official_function: OfficialFunction
    typical_selection_reasons: list[str] = Field(min_length=3, max_length=6)
    key_characteristics: list[str] = Field(min_length=4, max_length=10)
    typical_drawbacks: list[str] = Field(
        min_length=3,
        max_length=6,
        description=(
            "Типичные недостатки относительно альтернатив того же назначения. "
            "Если компонент морально устарел — скажи это через свойства "
            "(фиксированная логика, биполярные ключи, нет микрошага, "
            "слабее современных драйверов/контроллеров), "
            "БЕЗ полей «год выпуска», «эпоха», «1990-е» как отдельной метки. "
            "Устарелость должна быть читаема из недостатков."
        ),
    )
    absorbs_responsibilities: list[str] = Field(
        description=(
            "Какие функции компонент реально берёт на себя "
            "(что соседним чипам уже не нужно реализовывать)"
        ),
        min_length=2,
        max_length=5,
    )
    enables_neighbors: list[str] = Field(
        description="Что он даёт соседним компонентам",
        min_length=2,
        max_length=5,
    )
    constrains_neighbors: list[str] = Field(
        description=(
            "Какую жёсткость/ограничения навязывает системе: "
            "интерфейс, топология, эффективность, гибкость алгоритмов"
        ),
        min_length=2,
        max_length=5,
    )
    makes_less_valuable: list[str] = Field(
        description=(
            "Какие классы возможностей у соседних чипов он делает "
            "менее ценными или избыточными."
        ),
        min_length=1,
        max_length=4,
    )


class Insight(BaseModel):
    title: str = Field(description="Короткий заголовок без маркетинга")
    explanation: str = Field(
        description=(
            "Для synergies: сухая констатация цепочки ролей, без эпитетов, "
            "без перечисления преимуществ (не PWM/таймеры/«точные», «мощные»)."
        )
    )


class PointBundle(BaseModel):
    """Синергии: primary + два дополнительных (в отчёт идёт только primary)."""

    primary: Insight
    secondary: list[Insight] = Field(min_length=2, max_length=2)


class HypothesisTriple(BaseModel):
    """Три гипотезы: основная + две дополнительные."""

    primary: str = Field(description="Основная / наиболее правдоподобная гипотеза")
    secondary: list[str] = Field(
        description="Ровно две дополнительные гипотезы",
        min_length=2,
        max_length=2,
    )


class HypothesisCandidate(BaseModel):
    """Гипотеза с привязкой к профилю target-компонента."""

    text: str = Field(description="Формулировка гипотезы")
    grounds_in_profile: str = Field(
        description=(
            "На какую фразу type/purpose/key_characteristics TARGET "
            "опирается гипотеза. Без опоры на профиль target — недопустимо."
        )
    )
    compatible_with_profile: bool = Field(
        description=(
            "True только если гипотеза не противоречит type/purpose target. "
            "False, если требует интерфейс/роль, которых у target в профиле нет "
            "(например изолятор RS-485 между MCU и STEP/DIR-контроллером)."
        )
    )
    conflict_reason: str | None = Field(
        default=None,
        description="Если compatible_with_profile=False — кратко почему конфликт",
    )
    plausibility: int = Field(
        description="1–5 правдоподобие среди совместимых гипотез",
        ge=1,
        le=5,
    )


class HypothesisCandidateSet(BaseModel):
    items: list[HypothesisCandidate] = Field(min_length=3, max_length=6)


class HypothesisVerdict(BaseModel):
    """Вердикт совместимости одной гипотезы с профилем TARGET."""

    hypothesis: str
    compatible: bool
    reason: str = Field(
        description=(
            "Почему совместимо или нет. "
            "Несовместимо, если гипотеза связывает TARGET с соседом, "
            "чей purpose/type не стыкуется с purpose TARGET "
            "(разные классы интерфейса/роли)."
        )
    )


class HypothesisVerdictSet(BaseModel):
    verdicts: list[HypothesisVerdict] = Field(min_length=1)


class ContradictionPrimary(BaseModel):
    """Главное противоречие набора + гипотезы о цели такого объединения."""

    title: str = Field(
        description=(
            "Короткий заголовок главного противоречия / странности набора. "
            "Если есть устаревший компонент рядом с более способным — "
            "он должен быть в фокусе."
        )
    )
    intent_hypotheses: HypothesisTriple = Field(
        description=(
            "Три гипотезы: какую цель могли преследовать, объединяя компоненты "
            "таким странным образом. "
            "Это НЕ последствия конфликта («ограничит гибкость», «недоиспользует MCU»). "
            "Это гипотезы намерения проектировщика: зачем так сделали / "
            "какую задачу решали этим сочетанием. "
            "Пример тона: «нужно было сохранить совместимость со старым "
            "силовым каскадом/прошивкой»; «быстрый прототип на готовом модуле L297»; "
            "«разделение ответственности: MCU занят другим, шаговик отдан L297»."
        )
    )


class ComparisonResult(BaseModel):
    components: list[str]
    synergies: PointBundle = Field(
        description=(
            "Синергии = сухая цепочка «кто что делает кому». "
            "Без восторга и без рекламы периферии. "
            "В отчёт попадает только primary."
        )
    )
    contradiction: ContradictionPrimary = Field(
        description=(
            "Одно главное противоречие/странность набора + 3 гипотезы о цели "
            "такого объединения (intent_hypotheses: primary + 2 secondary). "
            "Если в наборе есть явно устаревший компонент рядом с "
            "современным/гибким — это должно бросаться в глаза в title "
            "(через свойства из drawbacks, не через «год»)."
        )
    )


class CandidateInsight(BaseModel):
    title: str
    explanation: str
    involved_parts: list[str] = Field(min_length=2)
    systemic_strength: int = Field(ge=1, le=5)
    interaction_type: str = Field(
        description=(
            "Тип взаимодействия: "
            "legacy_vs_capable | capability_underuse | complementary_roles | "
            "constraint_vs_strength | efficiency_mismatch | role_overlap | other. "
            "legacy_vs_capable — устаревший компонент в связке с более способным."
        )
    )


class ComparisonCandidates(BaseModel):
    synergy_candidates: list[CandidateInsight] = Field(min_length=3, max_length=6)
    contradiction_candidates: list[CandidateInsight] = Field(
        min_length=3, max_length=6
    )


class OpenQuestion(BaseModel):
    """Открытый вопрос, уточняющий недосказанную связь в архитектуре."""

    target_part: str = Field(description="Part number, к которому относится вопрос")
    question: str = Field(
        description=(
            "Конкретный вопрос, закрывающий недосказанный слот. "
            "Пример: «Гальваническая развязка ISO1450 — между какими двумя доменами?»"
        )
    )
    missing_slot: str = Field(
        description=(
            "Какой слот не заполнен: between_domains | for_what | "
            "instead_of | relative_to | boundary | other"
        )
    )
    source_claim: str = Field(
        description="Цитата/парафраз утверждения из synergy/contradiction, где дыра"
    )
    quality: int = Field(
        description=(
            "1–5: насколько ответ на вопрос меняет понимание архитектуры BOM. "
            "5 = определяет топологию/границу доменов; "
            "1 = косметика datasheet"
        ),
        ge=1,
        le=5,
    )
    why_quality: str = Field(description="Почему такая оценка качества")
    from_fallback: bool = Field(
        description="True, если выбран как fallback среди компонентов вне contradictions"
    )
    hypotheses: HypothesisTriple = Field(
        description=(
            "Три гипотезы ответа: основная + две дополнительные. "
            "Каждая должна быть совместима с type/purpose target-компонента "
            "из research-профиля. Гипотезы только из соседства в BOM "
            "без опоры на purpose target — недопустимы как primary."
        )
    )


class ProbeResult(BaseModel):
    """Результат зондирования недосказанных утверждений."""

    selected: OpenQuestion | None = Field(
        description="Лучший вопрос, если quality достаточный; иначе null"
    )
    candidates: list[OpenQuestion] = Field(
        description="Все рассмотренные кандидаты (для прозрачности)",
        min_length=0,
        max_length=6,
    )
    notes: str = Field(
        description="Кратко: как выбирали target и почему приняли/отклонили"
    )


class TopologyProblemSet(BaseModel):
    """Главная техническая проблема с точки зрения топологии платы."""

    primary: str = Field(
        description=(
            "Основная топологическая проблема платы, вытекающая из совместной "
            "работы компонентов. Только формулировка проблемы, без решения."
        )
    )
    secondary: list[str] = Field(
        description="Ровно две дополнительные топологические проблемы",
        min_length=2,
        max_length=2,
    )


class TopologySolutionSet(BaseModel):
    """Три варианта решения основной топологической проблемы."""

    primary: str = Field(
        description=(
            "Один основной вариант решения — цельный подход, "
            "не список из трёх разных мер. 1–2 предложения."
        )
    )
    secondary: list[str] = Field(
        description=(
            "Ровно два альтернативных варианта решения "
            "(другие подходы, не дополнения к primary)"
        ),
        min_length=2,
        max_length=2,
    )


class ArticleBrief(BaseModel):
    """Контекст для §1 и связки статьи — досбор перед генерацией текста."""

    project_name: str = Field(
        description="Краткое имя проекта / системы, в рамках которой сделано устройство"
    )
    engineering_task: str = Field(
        description="Инженерная задача одной фразой"
    )
    device_name: str = Field(
        description="Что разработано: имя устройства/модуля"
    )
    device_purpose: str = Field(
        description="Для чего устройство: назначение"
    )
    controlled_object: str = Field(
        description="Объект управления / что приводится в движение или контролируется"
    )
    architecture_decision: str = Field(
        description=(
            "Решение по архитектуре одной фразой "
            "(что выбрали сохранить/разделить/добавить)"
        )
    )
    architecture_reason: str = Field(
        description="Причина выбора из contradiction intent"
    )
    architecture_constraint: str = Field(
        description="Ограничение, которое повлияло на решение"
    )
    functional_chain: str = Field(
        description=(
            "Архитектура 2–3 предложениями: обычный связный текст по Synergy + "
            "open-question hypothesis. Без боли, конфликтов и интриги. "
            "Не копируй сухой synergy дословно — чуть разверни."
        )
    )
    architecture_topics_forbidden_in_problem: list[str] = Field(
        description=(
            "Темы/формулировки, которые уже закрыты описанием архитектуры "
            "и поэтому НЕ должны быть primary topology problem"
        ),
        min_length=2,
        max_length=5,
    )


class TopologyCritique(BaseModel):
    """Критика: не дублирует ли topology problem описание архитектуры."""

    ok: bool = Field(
        description="True, если primary problem не дублирует архитектуру"
    )
    overlap_reason: str = Field(
        description="Если ok=false — в чём дубль; если ok=true — кратко почему ок"
    )
    prefer_secondary_index: int | None = Field(
        default=None,
        description=(
            "Если ok=false и один из secondary лучше как primary — индекс 0 или 1; "
            "иначе null (нужна перегенерация)"
        ),
    )
    regen_hint: str = Field(
        description=(
            "Подсказка для перегенерации: на чём сфокусировать проблему "
            "(топология/трассировка/зоны), не повторяя архитектуру"
        )
    )


class ArticleDraft(BaseModel):
    """Черновик статьи по плану — без названий разделов в тексте."""

    title: str = Field(description="Короткий заголовок всей статьи (одно предложение/фраза)")
    section_what: str = Field(
        description=(
            "§1 одним ёмким предложением (допускается максимум два, если иначе нельзя): "
            "в рамках проекта / по задаче / разработано устройство / для назначения / "
            "объекта управления. Не дроби на два дутых предложения."
        )
    )
    section_why_architecture: str = Field(
        description=(
            "§2 одним абзацем: решение по архитектуре + причина + ограничение. "
            "Без заголовка."
        )
    )
    section_architecture: str = Field(
        description=(
            "§3: 2–3 обычных предложения по functional_chain. "
            "Без боли, конфликтов, интриги. Без заголовка."
        )
    )
    section_problem_solution: str = Field(
        description=(
            "Объединённый §4+§5: отчёт о том, что сделали, а не требование. "
            "Схема: «Чтобы [избежать/обеспечить …], [сделано …].» "
            "Только основная проблема + ОДНО основное решение (primary). "
            "Не подмешивай secondary-решения. "
            "Прошедшее/свершившееся: «размещены», «использованы», не «должна», "
            "«необходимо», «следует». "
            "Без вводных «Главная проблема заключается…», «Для решения проблемы…». "
            "1–3 предложения, без заголовка."
        )
    )
    full_text: str = Field(
        description=(
            "Полный текст: title + пустая строка + §1, §2, §3, "
            "section_problem_solution абзацами подряд. "
            "БЕЗ названий разделов внутри текста."
        )
    )


class GraphState(TypedDict):
    part_numbers: list[str]
    # Опциональный внешний контекст для §1 (если пусто — синтезируется).
    project_hint: str
    task_hint: str
    device_hint: str
    object_hint: str
    # True — пауза на выборе primary среди вариантов (нужен checkpointer).
    hitl: NotRequired[bool]
    # После batch HITL 1–3: бриф обновляется и идём к solutions, не в topology loop.
    hitl_early_applied: NotRequired[bool]
    profiles: Annotated[list[ComponentProfile], operator.add]
    comparison: ComparisonResult | None
    open_questions: ProbeResult | None
    article_brief: ArticleBrief | None
    topology_problems: TopologyProblemSet | None
    topology_solutions: TopologySolutionSet | None
    topology_feedback: str
    topology_regen_count: int
    article: ArticleDraft | None
    report: str


class ResearchState(TypedDict):
    part_number: str


# --- helpers ---


def _hitl_enabled(state: GraphState) -> bool:
    return bool(state.get("hitl"))


def _resolve_hitl_choice(options: list[str], choice: object) -> str:
    """Разбор ответа HITL: номер варианта или свой текст."""
    if isinstance(choice, dict):
        mode = choice.get("mode")
        if mode == "index" or ("index" in choice and mode != "custom"):
            idx = int(choice["index"])
            if idx < 0 or idx >= len(options):
                raise ValueError(f"index out of range: {idx}")
            return options[idx]
        if mode == "custom" or "text" in choice:
            text = str(choice.get("text", "")).strip()
            if not text:
                raise ValueError("empty custom text")
            return text
    if isinstance(choice, int):
        if choice < 0 or choice >= len(options):
            raise ValueError(f"index out of range: {choice}")
        return options[choice]
    text = str(choice).strip()
    if not text:
        raise ValueError("empty choice")
    if text.isdigit():
        idx = int(text)
        if 1 <= idx <= len(options):
            return options[idx - 1]
        if 0 <= idx < len(options):
            return options[idx]
    return text


def _reorder_string_triple(
    primary: str, secondary: list[str], chosen: str
) -> tuple[str, list[str]]:
    """Ставит chosen в primary; остальные два — в secondary."""
    options = [primary, *secondary]
    rest: list[str] = []
    for opt in options:
        if opt == chosen:
            continue
        if opt not in rest:
            rest.append(opt)
    while len(rest) < 2:
        rest.append(chosen)
    return chosen, rest[:2]


def _choice_question(
    *,
    kind: str,
    title: str,
    prompt: str,
    primary: str,
    secondary: list[str],
    extra: dict | None = None,
) -> dict:
    """Один вопрос HITL: варианты + метаданные."""
    item: dict = {
        "id": kind,
        "kind": kind,
        "title": title,
        "prompt": prompt,
        "options": [primary, *list(secondary)],
    }
    if extra:
        item.update(extra)
    return item


def _apply_choice_to_triple(
    primary: str, secondary: list[str], choice: object
) -> tuple[str, list[str]]:
    options = [primary, *secondary]
    chosen = _resolve_hitl_choice(options, choice)
    return _reorder_string_triple(primary, secondary, chosen)


def _answers_by_id(questions: list[dict], answers: object) -> dict[str, object]:
    """Сопоставляет ответы batch-interrupt с id вопросов."""
    if isinstance(answers, dict) and "answers" in answers:
        answers = answers["answers"]
    if isinstance(answers, dict):
        # {id: choice} или уже разобранные значения
        return answers
    if isinstance(answers, list):
        out: dict[str, object] = {}
        for q, ans in zip(questions, answers, strict=False):
            out[str(q["id"])] = ans
        return out
    raise ValueError(f"unexpected batch answers: {type(answers)!r}")


def _pick_string_primary(
    *,
    kind: str,
    title: str,
    prompt: str,
    primary: str,
    secondary: list[str],
    hitl: bool,
    extra: dict | None = None,
) -> tuple[str, list[str]]:
    """Авто: оставить primary. HITL: interrupt → номер или свой текст."""
    if not hitl:
        return primary, list(secondary)
    payload = _choice_question(
        kind=kind,
        title=title,
        prompt=prompt,
        primary=primary,
        secondary=secondary,
        extra=extra,
    )
    choice = interrupt(payload)
    return _apply_choice_to_triple(primary, secondary, choice)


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


# --- узлы ---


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


_GENERIC_PURPOSE_TOKENS = {
    "обеспечение",
    "обеспечивает",
    "гальванической",
    "гальваническая",
    "развязки",
    "развязка",
    "между",
    "различными",
    "частями",
    "системы",
    "системы",
    "для",
    "предотвращения",
    "передачи",
    "шумов",
    "защиты",
    "от",
    "и",
    "в",
    "на",
    "по",
    "с",
    "к",
    "компонент",
    "компонента",
    "цифрового",
    "сигнала",
    "сигналов",
    "данных",
    "управление",
    "управления",
    "изоляция",
    "изолятор",
    "интерфейса",
    "интерфейс",
    "интерфейсы",
}

# Известные классы интерфейсов/протоколов: гипотеза не может вводить
# такие токены, если их нет в профиле TARGET.
_INTERFACE_VOCAB: tuple[str, ...] = (
    "rs-485",
    "rs485",
    "rs-422",
    "rs422",
    "rs-232",
    "rs232",
    "can",
    "canfd",
    "can-fd",
    "usb",
    "ethernet",
    "eth",
    "spi",
    "i2c",
    "i²c",
    "uart",
    "usart",
    "lin",
    "flexray",
    "profibus",
    "modbus",
    "lvds",
    "pcie",
    "sata",
    "hdmi",
    "mipi",
    "jtag",
    "swd",
    "step/dir",
    "stepdir",
)


def _normalize_iface(token: str) -> str:
    t = token.lower().replace("²", "2").replace(" ", "")
    t = t.replace("rs485", "rs-485").replace("rs422", "rs-422").replace("rs232", "rs-232")
    t = t.replace("canfd", "can-fd").replace("stepdir", "step/dir")
    return t


def _extract_interface_tokens(text: str) -> set[str]:
    """Достаёт известные интерфейс/протокол-токены из текста."""
    low = text.lower().replace("²", "2")
    compact = re.sub(r"\s+", "", low)
    found: set[str] = set()
    for raw in _INTERFACE_VOCAB:
        norm = _normalize_iface(raw)
        needle = raw.lower().replace("²", "2")
        if needle in low or needle.replace("-", "") in compact.replace("-", ""):
            found.add(norm)
        # отдельное слово can не путать с "can" внутри других слов англ. — уже ок по vocab
    # также ловим RS‑485 с разными дефисами
    for m in re.finditer(r"rs[\s\-]?(\d{3})", low):
        found.add(f"rs-{m.group(1)}")
    return found


def _purpose_anchors(text: str) -> set[str]:
    """Достаёт нетривиальные якоря из purpose/type (протоколы, шины, роли)."""
    # Приоритет: конкретные интерфейсы из словаря.
    anchors = _extract_interface_tokens(text)
    if anchors:
        return anchors
    tokens = re.findall(r"[A-Za-zА-Яа-я0-9]+(?:-[A-Za-zА-Яа-я0-9]+)?", text.lower())
    for tok in tokens:
        if len(tok) < 3:
            continue
        if tok in _GENERIC_PURPOSE_TOKENS:
            continue
        anchors.add(tok)
    return anchors


def _hypothesis_preserves_anchors(hypothesis: str, anchors: set[str]) -> bool:
    if not anchors:
        return True
    h = hypothesis.lower().replace(" ", "")
    h_tokens = set(
        re.findall(r"[A-Za-zА-Яа-я0-9]+(?:-[A-Za-zА-Яа-я0-9]+)?", hypothesis.lower())
    )
    for a in anchors:
        a_norm = a.replace(" ", "")
        if a_norm in h or a in h_tokens:
            return True
        if a_norm.replace("-", "") in h.replace("-", ""):
            return True
    return False


def _hypothesis_invents_interfaces(hypothesis: str, allowed: set[str]) -> set[str]:
    """Интерфейсы в гипотезе, которых нет в профиле TARGET."""
    mentioned = _extract_interface_tokens(hypothesis)
    if not mentioned:
        return set()
    if not allowed:
        # если в профиле нет ни одного известного интерфейса —
        # запрещаем вводить любой из словаря (иначе модель додумает CAN/USB/...)
        return mentioned
    return {m for m in mentioned if m not in allowed}


def _ground_hypotheses_for_question(
    question: OpenQuestion,
    target_profile: ComponentProfile,
    all_profiles: list[ComponentProfile],
) -> HypothesisTriple:
    """Генерирует гипотезы, жёстко опираясь на type/purpose target."""
    others = [p for p in all_profiles if p.part_number != target_profile.part_number]
    others_brief = "\n".join(
        (
            f"- {p.part_number}: type={p.official_function.type}; "
            f"purpose={p.official_function.purpose}"
        )
        for p in others
    )
    target_brief = (
        f"part: {target_profile.part_number}\n"
        f"type: {target_profile.official_function.type}\n"
        f"purpose: {target_profile.official_function.purpose}\n"
        f"key_characteristics:\n"
        + "\n".join(f"  - {x}" for x in target_profile.key_characteristics)
        + "\nenables_neighbors:\n"
        + "\n".join(f"  - {x}" for x in target_profile.enables_neighbors)
        + "\nconstrains_neighbors:\n"
        + "\n".join(f"  - {x}" for x in target_profile.constrains_neighbors)
    )

    generator = probe_model.with_structured_output(HypothesisCandidateSet)
    raw = generator.invoke(
        [
            {
                "role": "system",
                "content": (
                    "Ты проверяешь гипотезы на согласованность с research-профилем.\n\n"
                    "Жёсткое правило: гипотеза по компоненту TARGET обязана быть "
                    "совместима с его type и purpose.\n\n"
                    "Универсальный тест:\n"
                    "1) Из purpose/type TARGET извлеки КОНКРЕТНЫЙ класс связи/"
                    "интерфейса/роли (не «цифровой сигнал вообще»).\n"
                    "2) Гипотеза допустима, только если продолжает этот же класс.\n"
                    "3) Если purpose TARGET называет конкретный интерфейс/домен "
                    "(шина, протокол, тип линии), primary-гипотеза должна "
                    "сохранять этот якорь; гипотеза, где якорь исчез и остались "
                    "только соседи из BOM — скорее всего false.\n"
                    "4) Гипотеза «TARGET между A и B»: проверь purpose A и B. "
                    "Если у соседа другой класс интерфейса/роли, чем у TARGET "
                    "(например контроллер шаговика STEP/DIR vs изолятор "
                    "конкретной шины данных) — compatible_with_profile=false.\n"
                    "5) Соседство в BOM само по себе НЕ основание для primary.\n"
                    "6) MCU может быть одним концом; второй конец всё равно "
                    "должен стыковаться с purpose TARGET.\n"
                    "7) ЗАПРЕЩЕНО добавлять в гипотезу интерфейсы/протоколы, "
                    "которых нет в профиле TARGET "
                    "(если в purpose только RS-485 — нельзя писать CAN/USB/Ethernet).\n\n"
                    "Сгенерируй 4–6 items, включая заведомо плохие с "
                    "compatible_with_profile=false, если они напрашиваются из BOM. "
                    "Пиши по-русски."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Вопрос: {question.question}\n"
                    f"Слот: {question.missing_slot}\n"
                    f"Source claim: {question.source_claim}\n\n"
                    f"## TARGET profile (жёсткий контекст)\n{target_brief}\n\n"
                    f"## Соседи в BOM\n{others_brief}\n\n"
                    "Верни кандидатов гипотез с grounds_in_profile, "
                    "compatible_with_profile и plausibility. "
                    "Primary-кандидаты должны сохранять якорь из purpose TARGET."
                ),
            },
        ]
    )

    # Независимый critic: ещё раз проверить каждую гипотезу против purpose TARGET.
    critic = probe_model.with_structured_output(HypothesisVerdictSet)
    verdicts = critic.invoke(
        [
            {
                "role": "system",
                "content": (
                    "Ты строгий critic согласованности гипотез с профилем TARGET.\n"
                    "Для каждой гипотезы реши compatible=true/false.\n\n"
                    "Сначала одной фразой зафиксируй якорь TARGET = "
                    "конкретный класс интерфейса/роли из его purpose/type.\n\n"
                    "compatible=false, если:\n"
                    "- гипотеза теряет якорь TARGET и подменяет его соседством в BOM;\n"
                    "- гипотеза связывает TARGET с соседом другого класса "
                    "интерфейса/роли, чем якорь TARGET;\n"
                    "- гипотеза требует от TARGET роль, которой нет в профиле;\n"
                    "- гипотеза добавляет интерфейс/протокол, которого нет "
                    "в type/purpose/key_characteristics TARGET "
                    "(пример: в профиле RS-485, а в гипотезе появился CAN).\n\n"
                    "compatible=true только если гипотеза продолжает якорь TARGET "
                    "и не вводит лишние интерфейсы.\n"
                    "При сомнении — false. По-русски в reason."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"TARGET:\n{target_brief}\n\n"
                    f"Соседи:\n{others_brief}\n\n"
                    "Гипотезы:\n"
                    + "\n".join(
                        f"{i}. {h.text}\n"
                        f"   self_grounds: {h.grounds_in_profile}\n"
                        f"   self_compatible: {h.compatible_with_profile}"
                        for i, h in enumerate(raw.items, 1)
                    )
                ),
            },
        ]
    )
    verdict_by_text = {
        v.hypothesis.strip().lower(): v for v in verdicts.verdicts
    }

    target_profile_text = (
        f"{target_profile.official_function.type} "
        f"{target_profile.official_function.purpose} "
        + " ".join(target_profile.key_characteristics)
    )
    target_anchors = _purpose_anchors(
        f"{target_profile.official_function.type} {target_profile.official_function.purpose}"
    )
    allowed_ifaces = _extract_interface_tokens(target_profile_text)

    compatible: list[HypothesisCandidate] = []
    rejected: list[str] = []
    for h in raw.items:
        key = h.text.strip().lower()
        verdict = verdict_by_text.get(key)
        # fuzzy match if exact text differs slightly
        if verdict is None:
            for vk, vv in verdict_by_text.items():
                if key in vk or vk in key:
                    verdict = vv
                    break
        ok = h.compatible_with_profile and bool(h.grounds_in_profile.strip())
        if verdict is not None:
            ok = ok and verdict.compatible
            if not verdict.compatible:
                rejected.append(f"{h.text} [{verdict.reason}]")
        # Детерминированный якорь из purpose TARGET: если якорь есть —
        # гипотеза должна его сохранять (универсально, не доменно).
        if ok and target_anchors and not _hypothesis_preserves_anchors(
            h.text, target_anchors
        ):
            ok = False
            rejected.append(
                f"{h.text} [потерян якорь purpose TARGET: {', '.join(sorted(target_anchors))}]"
            )
        # Запрет выдуманных интерфейсов/протоколов, которых нет в профиле TARGET.
        invented = _hypothesis_invents_interfaces(h.text, allowed_ifaces)
        if ok and invented:
            ok = False
            rejected.append(
                f"{h.text} [выдуманные интерфейсы вне профиля TARGET: "
                f"{', '.join(sorted(invented))}]"
            )
        if ok:
            compatible.append(h)
        elif verdict is None and not h.compatible_with_profile:
            rejected.append(f"{h.text} [{h.conflict_reason or 'self-incompatible'}]")

    compatible.sort(key=lambda h: h.plausibility, reverse=True)

    if len(compatible) >= 3:
        return HypothesisTriple(
            primary=compatible[0].text,
            secondary=[compatible[1].text, compatible[2].text],
        )

    # Добор только из совместимых формулировок.
    refill = probe_model.with_structured_output(HypothesisTriple)
    rejected_block = "\n".join(f"- {x}" for x in rejected) or "нет"
    kept_block = (
        "\n".join(
            f"- {h.text} (grounds: {h.grounds_in_profile})" for h in compatible
        )
        or "нет"
    )
    anchors_line = (
        f"Якоря purpose TARGET (обязательны в гипотезах): {', '.join(sorted(target_anchors))}"
        if target_anchors
        else "Явных якорей в purpose нет — опирайся на type/purpose целиком."
    )
    allowed_line = (
        f"Разрешённые интерфейсы/протоколы из профиля TARGET: "
        f"{', '.join(sorted(allowed_ifaces)) if allowed_ifaces else 'нет явных — не выдумывай CAN/USB/Ethernet/и т.п.'}"
    )
    forced = refill.invoke(
        [
            {
                "role": "system",
                "content": (
                    "Дай ровно 3 гипотезы ответа на вопрос. "
                    "Каждая ОБЯЗАНА опираться на type/purpose TARGET и сохранять "
                    "его конкретный якорь интерфейса/роли, если он есть. "
                    "ЗАПРЕЩЕНО добавлять интерфейсы/протоколы, которых нет "
                    "в профиле TARGET (нельзя дописывать CAN, USB, Ethernet и т.п., "
                    "если в профиле только RS-485). "
                    "Запрещено повторять отклонённые гипотезы. "
                    "Запрещено связывать TARGET с соседом, чей purpose "
                    "другого класса интерфейса/роли, чем у TARGET. "
                    "Primary — самая согласованная с профилем TARGET. "
                    "По-русски."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Вопрос: {question.question}\n\n"
                    f"TARGET:\n{target_brief}\n\n"
                    f"{anchors_line}\n"
                    f"{allowed_line}\n\n"
                    f"Соседи:\n{others_brief}\n\n"
                    f"Уже совместимые:\n{kept_block}\n\n"
                    f"Отклонённые (не повторять):\n{rejected_block}"
                ),
            },
        ]
    )

    def _accept(text: str) -> bool:
        if target_anchors and not _hypothesis_preserves_anchors(text, target_anchors):
            return False
        if _hypothesis_invents_interfaces(text, allowed_ifaces):
            return False
        return True

    # Финальный детерминированный отсев refill.
    pool = [forced.primary, *forced.secondary]
    kept = [t for t in pool if _accept(t)]
    for h in compatible:
        if h.text not in kept and _accept(h.text):
            kept.append(h.text)
        if len(kept) >= 3:
            break
    if len(kept) >= 3:
        return HypothesisTriple(primary=kept[0], secondary=kept[1:3])
    if len(kept) == 2:
        return HypothesisTriple(primary=kept[0], secondary=[kept[1], kept[1]])
    if len(kept) == 1:
        return HypothesisTriple(primary=kept[0], secondary=[kept[0], kept[0]])
    return forced


def probe_open_questions(state: GraphState) -> dict:
    """Ищет недосказанные реляционные утверждения и выбирает лучший вопрос."""
    comparison = state["comparison"]
    if comparison is None:
        return {
            "open_questions": ProbeResult(
                selected=None,
                candidates=[],
                notes="Нет comparison — зондирование пропущено.",
            )
        }

    profiles = _ordered_profiles(state)
    profiles_by_pn = {p.part_number: p for p in profiles}
    touched = _contradiction_touched_parts(comparison)
    untouched = [pn for pn in comparison.components if pn not in touched]

    synergy_text = _insight_blob(comparison.synergies)
    contradiction_text = _contradiction_blob(comparison.contradiction)
    profiles_text = "\n\n".join(_format_profile(p) for p in profiles)

    relational_hints = []
    for p in profiles:
        t = f"{p.official_function.type} {p.official_function.purpose}".lower()
        if any(
            key in t
            for key in (
                "изолят",
                "развяз",
                "буфер",
                "регулятор",
                "mux",
                "мультиплекс",
                "трансивер",
                "оптрон",
                "level shifter",
                "преобразоват",
            )
        ):
            relational_hints.append(
                f"{p.part_number}: type={p.official_function.type}; "
                f"purpose={p.official_function.purpose}"
            )

    prober = probe_model.with_structured_output(ProbeResult)
    probe = prober.invoke(
        [
            {
                "role": "system",
                "content": (
                    "Ты инженер, который ловит недосказанные утверждения в системном анализе BOM.\n\n"
                    "Цель: найти утверждения, где названа функция/роль, но не заполнены "
                    "обязательные аргументы связи. Классический пример:\n"
                    "«ISO1450 обеспечивает гальваническую развязку» — не сказано "
                    "между какими двумя доменами.\n\n"
                    "Ищи ненасыщенные реляционные claims, особенно в synergies:\n"
                    "- between_domains / for_what / boundary / relative_to\n\n"
                    "Не задавай слабые вопросы (корпус, цена, datasheet).\n\n"
                    "Оценка quality 1–5: 5 = определяет топологию/границу доменов.\n\n"
                    "Стратегия выбора target_part:\n"
                    "1) Дыры в формулировках synergies/contradictions.\n"
                    "2) Предпочитай компоненты вне contradictions (untouched).\n"
                    "3) Если quality < порога — fallback на untouched, from_fallback=true.\n"
                    "4) selected только если quality >= порога.\n\n"
                    "Для hypotheses на этом шаге можно дать черновик; "
                    "финальные гипотезы будут пересобраны с grounding в профиль TARGET. "
                    "Уже сейчас не предлагай primary, который противоречит "
                    "type/purpose TARGET из Profiles.\n"
                    "Пиши строго по-русски."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Компоненты: {', '.join(comparison.components)}\n"
                    f"Задеты contradictions: {', '.join(sorted(touched)) or '—'}\n"
                    f"Не задеты contradictions (приоритет fallback): "
                    f"{', '.join(untouched) or '—'}\n"
                    f"Порог quality для selected: {MIN_QUESTION_QUALITY}\n"
                    f"Реляционные компоненты: "
                    f"{'; '.join(relational_hints) or 'нет явных'}\n\n"
                    f"## Synergies\n{synergy_text}\n\n"
                    f"## Contradiction\n{contradiction_text}\n\n"
                    f"## Profiles\n{profiles_text}\n\n"
                    "Сгенерируй 2–5 candidates, выбери selected, заполни notes."
                ),
            },
        ]
    )

    # Пост-фильтр: не принимать selected ниже порога; поправить target_part.
    valid_pns = set(comparison.components)
    cleaned: list[OpenQuestion] = []
    for q in probe.candidates:
        pn = q.target_part.strip().upper()
        if pn not in valid_pns:
            for known in valid_pns:
                if known in pn or pn in known:
                    pn = known
                    break
        if pn not in valid_pns:
            continue
        q.target_part = pn
        cleaned.append(q)

    selected = probe.selected
    if selected is not None:
        spn = selected.target_part.strip().upper()
        if spn not in valid_pns:
            for known in valid_pns:
                if known in spn or spn in known:
                    spn = known
                    break
        selected.target_part = spn if spn in valid_pns else selected.target_part
        if selected.quality < MIN_QUESTION_QUALITY:
            pool = [
                q
                for q in cleaned
                if q.target_part in untouched or q.from_fallback
            ] or cleaned
            pool_sorted = sorted(pool, key=lambda q: q.quality, reverse=True)
            if pool_sorted and pool_sorted[0].quality >= MIN_QUESTION_QUALITY:
                selected = pool_sorted[0]
                selected.from_fallback = True
            else:
                selected = None
                probe.notes = (
                    (probe.notes or "")
                    + f" | selected сброшен: quality < {MIN_QUESTION_QUALITY}."
                ).strip(" |")

    if selected is None and cleaned:
        best = max(cleaned, key=lambda q: (q.quality, q.target_part in untouched))
        if best.quality >= MIN_QUESTION_QUALITY:
            if best.target_part in untouched:
                best.from_fallback = True
            selected = best

    if selected is not None and selected.target_part not in profiles_by_pn:
        selected = None

    # Финальные гипотезы: отдельный grounding в профиль TARGET.
    if selected is not None:
        target = profiles_by_pn[selected.target_part]
        selected.hypotheses = _ground_hypotheses_for_question(
            selected, target, profiles
        )
        probe.notes = (
            (probe.notes or "")
            + " | hypotheses grounded in target type/purpose."
        ).strip(" |")

    probe.candidates = cleaned[:6]
    probe.selected = selected
    return {"open_questions": probe}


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


def hitl_batch_early_choices(state: GraphState) -> dict:
    """HITL: вопросы 1–3 одним блоком после сбора всех кандидатов.

    1) гипотеза цели объединения
    2) гипотеза open question (если есть)
    3) топологическая проблема
    Вопрос 4 (решение) задаётся отдельно после этого — зависит от ответа на 3.
    """
    if not _hitl_enabled(state):
        return {}

    questions: list[dict] = []
    comparison = state.get("comparison")
    if comparison is not None:
        h = comparison.contradiction.intent_hypotheses
        questions.append(
            _choice_question(
                kind="intent_hypothesis",
                title="1. Гипотеза цели объединения компонентов",
                prompt=(
                    "Выберите основную гипотезу: зачем так собрали BOM. "
                    "Номер варианта или свой текст."
                ),
                primary=h.primary,
                secondary=h.secondary,
                extra={"contradiction_title": comparison.contradiction.title},
            )
        )

    probe = state.get("open_questions")
    if probe is not None and probe.selected is not None:
        q = probe.selected
        questions.append(
            _choice_question(
                kind="open_question_hypothesis",
                title="2. Гипотеза ответа на открытый вопрос",
                prompt=(
                    f"Вопрос: {q.question}\n"
                    "Выберите основную гипотезу ответа. "
                    "Номер варианта или свой текст."
                ),
                primary=q.hypotheses.primary,
                secondary=q.hypotheses.secondary,
                extra={
                    "target_part": q.target_part,
                    "question": q.question,
                },
            )
        )

    problems = state.get("topology_problems")
    if problems is not None:
        questions.append(
            _choice_question(
                kind="topology_problem",
                title="3. Основная топологическая проблема",
                prompt=(
                    "Выберите основную проблему разводки/топологии. "
                    "Номер варианта или свой текст."
                ),
                primary=problems.primary,
                secondary=problems.secondary,
            )
        )

    if not questions:
        return {"hitl_early_applied": True}

    answers = interrupt(
        {
            "kind": "batch_early",
            "title": "Выбор основных вариантов (вопросы 1–3)",
            "prompt": (
                "Все кандидаты уже собраны. Ответьте на каждый вопрос: "
                "номер варианта или свой текст."
            ),
            "questions": questions,
        }
    )
    by_id = _answers_by_id(questions, answers)
    updates: dict = {"hitl_early_applied": True}

    if comparison is not None and "intent_hypothesis" in by_id:
        h = comparison.contradiction.intent_hypotheses
        primary, secondary = _apply_choice_to_triple(
            h.primary, h.secondary, by_id["intent_hypothesis"]
        )
        comparison.contradiction.intent_hypotheses = HypothesisTriple(
            primary=primary,
            secondary=secondary,
        )
        updates["comparison"] = comparison

    if (
        probe is not None
        and probe.selected is not None
        and "open_question_hypothesis" in by_id
    ):
        q = probe.selected
        primary, secondary = _apply_choice_to_triple(
            q.hypotheses.primary,
            q.hypotheses.secondary,
            by_id["open_question_hypothesis"],
        )
        q.hypotheses = HypothesisTriple(primary=primary, secondary=secondary)
        probe.selected = q
        updates["open_questions"] = probe

    if problems is not None and "topology_problem" in by_id:
        primary, secondary = _apply_choice_to_triple(
            problems.primary,
            problems.secondary,
            by_id["topology_problem"],
        )
        updates["topology_problems"] = TopologyProblemSet(
            primary=primary,
            secondary=secondary,
        )

    return updates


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


def hitl_select_topology_solution(state: GraphState) -> dict:
    """HITL вопрос 4: решение — только после выбора проблемы (вопрос 3)."""
    solutions = state.get("topology_solutions")
    if solutions is None:
        return {}
    primary, secondary = _pick_string_primary(
        kind="topology_solution",
        title="4. Основное решение топологической проблемы",
        prompt=(
            "Выберите основное решение для статьи. "
            "Введите номер варианта или свой текст."
        ),
        primary=solutions.primary,
        secondary=solutions.secondary,
        hitl=_hitl_enabled(state),
        extra={
            "problem": (
                state["topology_problems"].primary
                if state.get("topology_problems")
                else ""
            ),
        },
    )
    return {
        "topology_solutions": TopologySolutionSet(
            primary=primary,
            secondary=secondary,
        )
    }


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


def _build_graph_builder() -> StateGraph:
    return (
        StateGraph(GraphState)
        .add_node("normalize_part_numbers", normalize_part_numbers)
        .add_node("research_component", research_component)
        .add_node("compare_profiles", compare_profiles)
        .add_node("probe_open_questions", probe_open_questions)
        .add_node("synthesize_article_brief", synthesize_article_brief)
        .add_node("identify_topology_problems", identify_topology_problems)
        .add_node("critique_topology_vs_architecture", critique_topology_vs_architecture)
        .add_node("hitl_batch_early_choices", hitl_batch_early_choices)
        .add_node("propose_topology_solutions", propose_topology_solutions)
        .add_node("hitl_select_topology_solution", hitl_select_topology_solution)
        .add_node("generate_article", generate_article)
        .add_node("build_report", build_report)
        .add_edge(START, "normalize_part_numbers")
        .add_conditional_edges(
            "normalize_part_numbers",
            fan_out_research,
            ["research_component"],
        )
        .add_edge("research_component", "compare_profiles")
        .add_edge("compare_profiles", "probe_open_questions")
        .add_edge("probe_open_questions", "synthesize_article_brief")
        .add_conditional_edges(
            "synthesize_article_brief",
            route_after_article_brief,
            ["identify_topology_problems", "propose_topology_solutions"],
        )
        .add_edge("identify_topology_problems", "critique_topology_vs_architecture")
        .add_conditional_edges(
            "critique_topology_vs_architecture",
            route_after_topology_critique,
            ["identify_topology_problems", "hitl_batch_early_choices"],
        )
        .add_conditional_edges(
            "hitl_batch_early_choices",
            route_after_hitl_batch,
            ["synthesize_article_brief", "propose_topology_solutions"],
        )
        .add_edge("propose_topology_solutions", "hitl_select_topology_solution")
        .add_edge("hitl_select_topology_solution", "generate_article")
        .add_edge("generate_article", "build_report")
        .add_edge("build_report", END)
    )


def build_graph(*, hitl: bool = False, checkpointer=None):
    """Собирает граф. Для HITL нужен checkpointer."""
    kwargs: dict = {"name": "PCB Component Describer"}
    if hitl or checkpointer is not None:
        if checkpointer is None:
            from langgraph.checkpoint.memory import MemorySaver

            checkpointer = MemorySaver()
        kwargs["checkpointer"] = checkpointer
    return _build_graph_builder().compile(**kwargs)


# Экспорт для LangGraph Studio (авто-режим, без checkpointer).
graph = build_graph()

