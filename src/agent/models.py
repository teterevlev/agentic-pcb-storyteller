"""Pydantic-схемы и GraphState."""

from __future__ import annotations

import operator
import os
from typing import Annotated, NotRequired

from pydantic import BaseModel, Field
from typing_extensions import TypedDict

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

