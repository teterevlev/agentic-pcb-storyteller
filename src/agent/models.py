"""Pydantic schemas and GraphState."""

from __future__ import annotations

import operator
import os
from typing import Annotated, NotRequired

from pydantic import BaseModel, Field
from typing_extensions import TypedDict

MIN_QUESTION_QUALITY = int(os.getenv("MIN_QUESTION_QUALITY", "4"))
MAX_TOPOLOGY_REGENS = int(os.getenv("MAX_TOPOLOGY_REGENS", "2"))

WRITING_STYLE = (
    "Global style: minimal filler, concise sentences, no marketing and no "
    "bureaucratic phrasing such as \"critically important\", \"high reliability\", "
    "\"ensuring safety and stability\". "
    "Do not write two short sentences where one suffices. "
    "Plain narrative language, no meta introductions."
)


# --- data schemas ---


class OfficialFunction(BaseModel):
    """Official function of a component."""

    type: str = Field(
        description=(
            "Exact component type. Do not confuse levels: "
            "logic controller ≠ power stage ≠ MCU. "
            "Example: \"stepper motor controller (logic/translator)\", "
            "\"dual full bridge / power driver\", "
            "\"32-bit ARM Cortex-M4 microcontroller\"."
        )
    )
    purpose: str = Field(
        description=(
            "Typical purpose / role in the system. "
            "Always specify the concrete application class or interface "
            "when characteristic of the component "
            "(e.g. RS-485, USB, Ethernet, STEP/DIR stepper, "
            "12V power bus), not a generic phrase such as "
            "\"between various parts of the system\"."
        )
    )


class ComponentProfile(BaseModel):
    """Profile of a single electronic component."""

    part_number: str
    official_function: OfficialFunction
    typical_selection_reasons: list[str] = Field(min_length=3, max_length=6)
    key_characteristics: list[str] = Field(min_length=4, max_length=10)
    typical_drawbacks: list[str] = Field(
        min_length=3,
        max_length=6,
        description=(
            "Typical drawbacks relative to alternatives with the same purpose. "
            "If the component is morally obsolete — state it through properties "
            "(fixed logic, bipolar switches, no microstepping, "
            "weaker than modern drivers/controllers), "
            "WITHOUT fields such as \"release year\", \"era\", \"1990s\" as a separate label. "
            "Obsolescence must be readable from the drawbacks."
        ),
    )
    absorbs_responsibilities: list[str] = Field(
        description=(
            "Which functions the component actually takes on "
            "(what neighboring chips no longer need to implement)"
        ),
        min_length=2,
        max_length=5,
    )
    enables_neighbors: list[str] = Field(
        description="What it provides to neighboring components",
        min_length=2,
        max_length=5,
    )
    constrains_neighbors: list[str] = Field(
        description=(
            "What rigidity/constraints it imposes on the system: "
            "interface, topology, efficiency, algorithm flexibility"
        ),
        min_length=2,
        max_length=5,
    )
    makes_less_valuable: list[str] = Field(
        description=(
            "Which capability classes of neighboring chips it makes "
            "less valuable or redundant."
        ),
        min_length=1,
        max_length=4,
    )


class Insight(BaseModel):
    title: str = Field(description="Short title without marketing language")
    explanation: str = Field(
        description=(
            "For synergies: dry statement of the role chain, no epithets, "
            "no listing of advantages (not PWM/timers/\"precise\", \"powerful\")."
        )
    )


class PointBundle(BaseModel):
    """Synergies: primary + two additional (only primary goes into the report)."""

    primary: Insight
    secondary: list[Insight] = Field(min_length=2, max_length=2)


class HypothesisTriple(BaseModel):
    """Three hypotheses: primary + two additional."""

    primary: str = Field(description="Primary / most plausible hypothesis")
    secondary: list[str] = Field(
        description="Exactly two additional hypotheses",
        min_length=2,
        max_length=2,
    )


class HypothesisCandidate(BaseModel):
    """Hypothesis tied to the target component profile."""

    text: str = Field(description="Hypothesis wording")
    grounds_in_profile: str = Field(
        description=(
            "Which phrase from type/purpose/key_characteristics of the TARGET "
            "the hypothesis relies on. A hypothesis without support in the target profile is not allowed."
        )
    )
    compatible_with_profile: bool = Field(
        description=(
            "True only if the hypothesis does not contradict the target's type/purpose. "
            "False if it requires an interface/role absent from the target profile "
            "(e.g. RS-485 isolator between MCU and STEP/DIR controller)."
        )
    )
    conflict_reason: str | None = Field(
        default=None,
        description="If compatible_with_profile=False — brief reason for the conflict",
    )
    plausibility: int = Field(
        description="1–5 plausibility among compatible hypotheses",
        ge=1,
        le=5,
    )


class HypothesisCandidateSet(BaseModel):
    items: list[HypothesisCandidate] = Field(min_length=3, max_length=6)


class HypothesisVerdict(BaseModel):
    """Compatibility verdict for one hypothesis against the TARGET profile."""

    hypothesis: str
    compatible: bool
    reason: str = Field(
        description=(
            "Why compatible or not. "
            "Incompatible if the hypothesis links TARGET to a neighbor "
            "whose purpose/type does not align with the TARGET's purpose "
            "(different interface/role classes)."
        )
    )


class HypothesisVerdictSet(BaseModel):
    verdicts: list[HypothesisVerdict] = Field(min_length=1)


class ContradictionPrimary(BaseModel):
    """Main contradiction of the set + hypotheses about the purpose of such a combination."""

    title: str = Field(
        description=(
            "Short title of the main contradiction / oddity of the set. "
            "If an obsolete component sits next to a more capable one — "
            "it must be in focus."
        )
    )
    intent_hypotheses: HypothesisTriple = Field(
        description=(
            "Three hypotheses: what goal might have been pursued by combining "
            "components in such an odd way. "
            "These are NOT consequences of the conflict (\"will limit flexibility\", \"underuses MCU\"). "
            "These are designer-intent hypotheses: why it was done this way / "
            "what problem this combination was meant to solve. "
            "Example tone: \"needed to preserve compatibility with an old "
            "power stage/firmware\"; \"quick prototype on a ready-made L297 module\"; "
            "\"separation of responsibilities: MCU busy elsewhere, stepper handed to L297\"."
        )
    )


class ComparisonResult(BaseModel):
    components: list[str]
    synergies: PointBundle = Field(
        description=(
            "Synergies = dry chain of \"who does what for whom\". "
            "No enthusiasm and no peripheral marketing. "
            "Only primary goes into the report."
        )
    )
    contradiction: ContradictionPrimary = Field(
        description=(
            "One main contradiction/oddity of the set + 3 hypotheses about the purpose "
            "of such a combination (intent_hypotheses: primary + 2 secondary). "
            "If the set contains a clearly obsolete component next to a "
            "modern/flexible one — it must stand out in the title "
            "(via properties from drawbacks, not via \"year\")."
        )
    )


class CandidateInsight(BaseModel):
    title: str
    explanation: str
    involved_parts: list[str] = Field(min_length=2)
    systemic_strength: int = Field(ge=1, le=5)
    interaction_type: str = Field(
        description=(
            "Interaction type: "
            "legacy_vs_capable | capability_underuse | complementary_roles | "
            "constraint_vs_strength | efficiency_mismatch | role_overlap | other. "
            "legacy_vs_capable — obsolete component paired with a more capable one."
        )
    )


class ComparisonCandidates(BaseModel):
    synergy_candidates: list[CandidateInsight] = Field(min_length=3, max_length=6)
    contradiction_candidates: list[CandidateInsight] = Field(
        min_length=3, max_length=6
    )


class OpenQuestion(BaseModel):
    """Open question clarifying an unstated connection in the architecture."""

    target_part: str = Field(description="Part number the question relates to")
    question: str = Field(
        description=(
            "Concrete question that closes an unstated slot. "
            "Example: \"Galvanic isolation ISO1450 — between which two domains?\""
        )
    )
    missing_slot: str = Field(
        description=(
            "Which slot is unfilled: between_domains | for_what | "
            "instead_of | relative_to | boundary | other"
        )
    )
    source_claim: str = Field(
        description="Quote/paraphrase of the claim from synergy/contradiction where the gap appears"
    )
    quality: int = Field(
        description=(
            "1–5: how much answering the question changes understanding of the BOM architecture. "
            "5 = defines topology/domain boundary; "
            "1 = datasheet cosmetic detail"
        ),
        ge=1,
        le=5,
    )
    why_quality: str = Field(description="Why this quality rating")
    from_fallback: bool = Field(
        description="True if selected as fallback among components outside contradictions"
    )
    hypotheses: HypothesisTriple = Field(
        description=(
            "Three answer hypotheses: primary + two additional. "
            "Each must be compatible with the target component's type/purpose "
            "from the research profile. Hypotheses drawn only from BOM neighborhood "
            "without support in the target's purpose — not allowed as primary."
        )
    )


class ProbeResult(BaseModel):
    """Result of probing unstated claims."""

    selected: OpenQuestion | None = Field(
        description="Best question if quality is sufficient; otherwise null"
    )
    candidates: list[OpenQuestion] = Field(
        description="All candidates considered (for transparency)",
        min_length=0,
        max_length=6,
    )
    notes: str = Field(
        description="Briefly: how the target was chosen and why accepted/rejected"
    )


class TopologyProblemSet(BaseModel):
    """Main technical problem from the board topology perspective."""

    primary: str = Field(
        description=(
            "Main board topology problem arising from the joint operation of components. "
            "Problem statement only, no solution."
        )
    )
    secondary: list[str] = Field(
        description="Exactly two additional topology problems",
        min_length=2,
        max_length=2,
    )


class TopologySolutionSet(BaseModel):
    """Three options for solving the main topology problem."""

    primary: str = Field(
        description=(
            "One main solution option — a cohesive approach, "
            "not a list of three separate measures. 1–2 sentences."
        )
    )
    secondary: list[str] = Field(
        description=(
            "Exactly two alternative solution options "
            "(different approaches, not additions to primary)"
        ),
        min_length=2,
        max_length=2,
    )


class ArticleBrief(BaseModel):
    """Context for §1 and article linkage — pre-assembly before text generation."""

    project_name: str = Field(
        description="Brief project / system name within which the device was built"
    )
    engineering_task: str = Field(
        description="Engineering task in one sentence"
    )
    device_name: str = Field(
        description="What was developed: device/module name"
    )
    device_purpose: str = Field(
        description="What the device is for: purpose"
    )
    controlled_object: str = Field(
        description="Controlled object / what is driven or monitored"
    )
    architecture_decision: str = Field(
        description=(
            "Architecture decision in one sentence "
            "(what was chosen to preserve/separate/add)"
        )
    )
    architecture_reason: str = Field(
        description="Reason for the choice from contradiction intent"
    )
    architecture_constraint: str = Field(
        description="Constraint that influenced the decision"
    )
    functional_chain: str = Field(
        description=(
            "Architecture in 2–3 sentences: plain connected text from Synergy + "
            "open-question hypothesis. No pain, conflicts, or intrigue. "
            "Do not copy dry synergy verbatim — expand slightly."
        )
    )
    architecture_topics_forbidden_in_problem: list[str] = Field(
        description=(
            "Topics/wordings already covered by the architecture description "
            "and therefore must NOT be the primary topology problem"
        ),
        min_length=2,
        max_length=5,
    )


class TopologyCritique(BaseModel):
    """Critique: does the topology problem duplicate the architecture description."""

    ok: bool = Field(
        description="True if primary problem does not duplicate the architecture"
    )
    overlap_reason: str = Field(
        description="If ok=false — what overlaps; if ok=true — brief reason it is fine"
    )
    prefer_secondary_index: int | None = Field(
        default=None,
        description=(
            "If ok=false and one of secondary is better as primary — index 0 or 1; "
            "otherwise null (regeneration needed)"
        ),
    )
    regen_hint: str = Field(
        description=(
            "Hint for regeneration: what to focus the problem on "
            "(topology/routing/zones), without repeating the architecture"
        )
    )


class ArticleDraft(BaseModel):
    """Article draft per plan — no section titles in the text."""

    title: str = Field(description="Short title for the entire article (one sentence/phrase)")
    section_what: str = Field(
        description=(
            "§1 in one concise sentence (two at most if unavoidable): "
            "within the project / for the task / device developed / for purpose / "
            "controlled object. Do not split into two bloated sentences."
        )
    )
    section_why_architecture: str = Field(
        description=(
            "§2 in one paragraph: architecture decision + reason + constraint. "
            "No heading."
        )
    )
    section_architecture: str = Field(
        description=(
            "§3: 2–3 plain sentences from functional_chain. "
            "No pain, conflicts, intrigue. No heading."
        )
    )
    section_problem_solution: str = Field(
        description=(
            "Combined §4+§5: report of what was done, not a requirement. "
            "Pattern: \"To [avoid/ensure …], [done …].\" "
            "Main problem + ONE main solution (primary) only. "
            "Do not mix in secondary solutions. "
            "Past/completed tense: \"placed\", \"used\", not \"must\", "
            "\"necessary\", \"should\". "
            "No openings like \"The main problem is…\", \"To solve the problem…\". "
            "1–3 sentences, no heading."
        )
    )
    full_text: str = Field(
        description=(
            "Full text: title + blank line + §1, §2, §3, "
            "section_problem_solution as consecutive paragraphs. "
            "NO section titles inside the text."
        )
    )


class GraphState(TypedDict):
    part_numbers: list[str]
    # Optional external context for §1 (synthesized if empty).
    project_hint: str
    task_hint: str
    device_hint: str
    object_hint: str
    # Free-text generation language: en | ru (default en).
    output_lang: NotRequired[str]
    # True — pause for primary selection among variants (checkpointer required).
    hitl: NotRequired[bool]
    # After batch HITL 1–3: brief is updated and we go to solutions, not topology loop.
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
    output_lang: NotRequired[str]
