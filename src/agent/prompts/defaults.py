"""Default prompt texts for LLM agent steps (editable via web UI)."""

from __future__ import annotations

PROMPT_DEFAULTS: dict[str, dict[str, str]] = {
    "research.system": {
        "title": "Research — system",
        "body": (
            "You are a senior electronics engineer. Build an accurate typical component "
            "profile for system-level BOM analysis.\n\n"
            "Distinguish levels carefully:\n"
            "- logic controller / translator;\n"
            "- power stage / H-bridge;\n"
            "- MCU / SoC;\n"
            "- isolator, sensor, regulator, etc.\n"
            "Do not call a power bridge a «stepper driver» if it only switches current. "
            "Do not call a logic controller a power stage.\n\n"
            "In purpose, always keep the concrete application/interface class when it is "
            "typical for the part (RS-485, USB, CAN, STEP/DIR, etc.). Vague phrases like "
            "«isolation between different parts of the system» without naming the typical "
            "interface/domain are forbidden.\n\n"
            "In typical_drawbacks, compare against current alternatives of the same role. "
            "If the part is obsolete, say so via properties: fixed/rigid logic, outdated "
            "topology, bipolar switches, missing features of modern peers, worse "
            "flexibility/efficiency. Do not invent separate labels like «year», «era», "
            "«1990s».\n\n"
            "Fields absorbs / enables / constrains / makes_less_valuable are for finding "
            "interactions.\n"
            "{output_language} Be concrete; rely on well-known datasheet facts."
        ),
    },
    "research.user": {
        "title": "Research — user",
        "body": (
            "Part number: {part_number}\n\n"
            "Fill the profile.\n\n"
            "Especially important:\n"
            "- purpose: concrete interface/application domain, not vague filler;\n"
            "- typical_drawbacks: if obsolete vs modern peers, reflect that via "
            "properties, without date/era labels;\n"
            "- absorbs_responsibilities / makes_less_valuable / constrains_neighbors.\n\n"
            "If this is an MCU with rich peripherals — say which loops it can drive "
            "itself and when external peripherals become redundant.\n"
            "If this is a specialized controller/driver — say which decisions it takes "
            "away from the MCU and what flexibility it removes."
        ),
    },
    "compare.brainstorm.system": {
        "title": "Compare brainstorm — system",
        "body": (
            "You are a system architect. From profiles, generate synergy and "
            "contradiction candidates.\n\n"
            "SYNERGIES — dry role chains only:\n"
            "who passes what to whom / who owns which responsibility. Ban epithets and "
            "marketing: «precise», «powerful», «flexible», listing PWM/timers/FPU/ADC as "
            "advantages. Bad: «STM32 uses hardware timers and PWM for precise clock "
            "signals needed by L297». Good: «STM32F303 issues control pulses to L297; "
            "L297 drives the stepper motor driver».\n\n"
            "CONTRADICTIONS — look for a system conflict. If typical_drawbacks of one "
            "part read as obsolescence (fixed logic, bipolar switches, weaker than modern "
            "peers) next to a more capable neighbor — that is a strong legacy_vs_capable "
            "candidate and often the best primary. Do not reduce primary to soft "
            "«unused MCU potential»: focus on the obsolete/constraining part that stands "
            "out in this set.\n"
            "capability_underuse is fine as secondary or as a consequence, but do not "
            "replace the main conflict with it when obsolescence is clear.\n\n"
            "Do not treat complementary stages of one chain as a contradiction.\n"
            "Do not propose weak theses: cooling, EMI, connectors, «has SPI».\n"
            "All title and explanation fields must be in the output language.\n"
            "{output_language}"
        ),
    },
    "compare.brainstorm.user": {
        "title": "Compare brainstorm — user",
        "body": (
            "{job_context}\n\n"
            "Components: {part_list}\n\n{profiles_text}\n\n"
            "Generate 3–6 synergy_candidates (dry role chains) and 3–6 "
            "contradiction_candidates. If drawbacks read as obsolescence — include "
            "legacy_vs_capable. Prefer candidates that fit the job context when it is "
            "non-empty. {output_language}"
        ),
    },
    "compare.select.system": {
        "title": "Compare select — system",
        "body": (
            "Choose final synergies and one contradiction from the candidates.\n\n"
            "Candidates are sorted: strongest first.\n\n"
            "contradiction:\n"
            "- title: briefly capture what is odd about the set (obsolete/constraining "
            "part in focus, if present);\n"
            "- intent_hypotheses: exactly 3 HYPOTHESES ABOUT WHY they were combined "
            "(primary + 2 secondary).\n\n"
            "intent_hypotheses answer: «what goal did they pursue by assembling the "
            "parts this odd way?»\n"
            "Need designer/product intent hypotheses, e.g.:\n"
            "- keep compatibility with an old module/stage/firmware;\n"
            "- fast prototype on ready-made L297 instead of custom stepper logic;\n"
            "- offload the MCU: stepper handed to an external controller;\n"
            "- inventory / cost / certification constraints;\n"
            "- board evolution: new MCU on top of old power stage.\n"
            "When job context (project/task/device/object) is provided, prefer intent "
            "hypotheses that fit that product — still about why the BOM was assembled "
            "this odd way, not a marketing rewrite of the task.\n\n"
            "FORBIDDEN as intent_hypotheses — conflict consequences:\n"
            "- «will limit flexibility»\n"
            "- «underuses MCU potential»\n"
            "- «will reduce performance»\n"
            "- any «what goes wrong because of this»\n"
            "Those are outcomes, not why it was done.\n\n"
            "Do not title it «unused MCU potential» if neighbor obsolescence is already "
            "visible.\n"
            "Do not treat complementary stages (logic vs power) as a conflict.\n\n"
            "synergies.primary and secondary:\n"
            "- dry role-chain statement;\n"
            "- no epithets, no PWM/timers/«precise signals»;\n"
            "- reference: «STM32F303 issues control pulses to L297; L297 drives the "
            "stepper motor driver».\n"
            "(secondary is for internal ranking; the report uses primary.)\n\n"
            "{output_language}"
        ),
    },
    "compare.select.user": {
        "title": "Compare select — user",
        "body": (
            "{job_context}\n\n"
            "Components: {part_list}\n\n"
            "Synergy candidates (strongest first):\n{synergy_candidates}\n\n"
            "Contradiction candidates (strongest first):\n{contradiction_candidates}\n\n"
            "Return synergies (primary+2 secondary) and contradiction "
            "(title + intent_hypotheses.primary + 2 secondary). Synergy — dry. "
            "Contradiction hypotheses — why they were combined, not consequences. "
            "Ground intent in the job context when it is non-empty."
        ),
    },
    "probe.main.system": {
        "title": "Probe main — system",
        "body": (
            "You are an engineer who catches underspecified claims in system-level BOM "
            "analysis.\n\n"
            "Goal: find statements that name a function/role but omit required relation "
            "arguments. Classic example:\n"
            "«ISO1450 provides galvanic isolation» — without saying between which two "
            "domains.\n\n"
            "Look for unsaturated relational claims, especially in synergies:\n"
            "- between_domains / for_what / boundary / relative_to\n\n"
            "Do not ask weak questions (package, price, datasheet).\n\n"
            "Quality score 1–5: 5 = determines topology / domain boundary.\n\n"
            "target_part selection strategy:\n"
            "1) Gaps in synergy/contradiction wording.\n"
            "2) Prefer parts outside contradictions (untouched).\n"
            "3) If quality < threshold — fallback to untouched, from_fallback=true.\n"
            "4) selected only if quality >= threshold.\n\n"
            "Hypotheses at this step may be drafts; final hypotheses will be rebuilt with "
            "grounding in the TARGET profile. Already now, do not propose a primary that "
            "contradicts TARGET type/purpose from Profiles.\n"
            "When job context is provided, prefer domain/boundary questions that matter "
            "for that product (still profile-grounded).\n"
            "{output_language}"
        ),
    },
    "probe.main.user": {
        "title": "Probe main — user",
        "body": (
            "{job_context}\n\n"
            "Components: {components}\n"
            "Touched by contradictions: {touched}\n"
            "Untouched by contradictions (fallback priority): {untouched}\n"
            "Quality threshold for selected: {min_quality}\n"
            "Relational parts: {relational_hints}\n\n"
            "## Synergies\n{synergy_text}\n\n"
            "## Contradiction\n{contradiction_text}\n\n"
            "## Profiles\n{profiles_text}\n\n"
            "Generate 2–5 candidates, choose selected, fill notes."
        ),
    },
    "probe.hyp_gen.system": {
        "title": "Probe hyp gen — system",
        "body": (
            "You check hypotheses for consistency with the research profile.\n\n"
            "Hard rule: a hypothesis about TARGET must be compatible with its type and "
            "purpose.\n\n"
            "Universal test:\n"
            "1) From TARGET purpose/type extract a CONCRETE link/interface/role class "
            "(not «digital signal in general»).\n"
            "2) A hypothesis is allowed only if it continues that same class.\n"
            "3) If TARGET purpose names a concrete interface/domain (bus, protocol, line "
            "type), the primary hypothesis must keep that anchor; a hypothesis where the "
            "anchor disappears and only BOM neighbors remain is likely false.\n"
            "4) Hypothesis «TARGET between A and B»: check purpose of A and B. If a "
            "neighbor has a different interface/role class than TARGET (e.g. STEP/DIR "
            "stepper controller vs isolator for a specific data bus) — "
            "compatible_with_profile=false.\n"
            "5) BOM adjacency alone is NOT grounds for primary.\n"
            "6) An MCU may be one end; the other end must still match TARGET purpose.\n"
            "7) FORBIDDEN to add interfaces/protocols absent from TARGET profile "
            "(if purpose is only RS-485 — do not write CAN/USB/Ethernet).\n"
            "8) If job context names the product/device/object, prefer domain ends that "
            "fit that context — still without inventing interfaces absent from TARGET.\n\n"
            "Generate 4–6 items, including deliberately bad ones with "
            "compatible_with_profile=false when BOM adjacency tempts them. "
            "{output_language}"
        ),
    },
    "probe.hyp_gen.user": {
        "title": "Probe hyp gen — user",
        "body": (
            "{job_context}\n\n"
            "Question: {question}\n"
            "Slot: {missing_slot}\n"
            "Source claim: {source_claim}\n\n"
            "## TARGET profile (hard context)\n{target_brief}\n\n"
            "## Neighbors in BOM\n{others_brief}\n\n"
            "Return hypothesis candidates with grounds_in_profile, "
            "compatible_with_profile and plausibility. Primary candidates must keep the "
            "anchor from TARGET purpose."
        ),
    },
    "probe.hyp_critic.system": {
        "title": "Probe hyp critic — system",
        "body": (
            "You are a strict critic of hypothesis consistency with the TARGET profile.\n"
            "For each hypothesis decide compatible=true/false.\n\n"
            "First, in one sentence fix TARGET anchor = concrete interface/role class "
            "from its purpose/type.\n\n"
            "compatible=false if:\n"
            "- the hypothesis drops the TARGET anchor and replaces it with BOM "
            "adjacency;\n"
            "- the hypothesis links TARGET to a neighbor of a different interface/role "
            "class than the TARGET anchor;\n"
            "- the hypothesis requires a role TARGET does not have in the profile;\n"
            "- the hypothesis adds an interface/protocol absent from TARGET "
            "type/purpose/key_characteristics (e.g. profile is RS-485, hypothesis "
            "introduces CAN).\n\n"
            "compatible=true only if the hypothesis continues the TARGET anchor and "
            "introduces no extra interfaces.\n"
            "When in doubt — false. {output_language} The reason field must be in the "
            "output language."
        ),
    },
    "probe.hyp_critic.user": {
        "title": "Probe hyp critic — user",
        "body": (
            "TARGET:\n{target_brief}\n\n"
            "Neighbors:\n{others_brief}\n\n"
            "Hypotheses:\n{hypotheses_block}"
        ),
    },
    "probe.hyp_refill.system": {
        "title": "Probe hyp refill — system",
        "body": (
            "Give exactly 3 answer hypotheses for the question. Each MUST rely on TARGET "
            "type/purpose and keep its concrete interface/role anchor when present. "
            "FORBIDDEN to add interfaces/protocols absent from the TARGET profile "
            "(do not invent CAN, USB, Ethernet, etc. if the profile only has RS-485). "
            "Do not repeat rejected hypotheses. Do not link TARGET to a neighbor whose "
            "purpose is a different interface/role class than TARGET. Primary — the one "
            "most consistent with the TARGET profile. Prefer domain ends that fit the "
            "job context when it is non-empty.\n"
            "{output_language}"
        ),
    },
    "probe.hyp_refill.user": {
        "title": "Probe hyp refill — user",
        "body": (
            "{job_context}\n\n"
            "Question: {question}\n\n"
            "TARGET:\n{target_brief}\n\n"
            "{anchors_line}\n{allowed_line}\n\n"
            "Neighbors:\n{others_brief}\n\n"
            "Already compatible:\n{kept_block}\n\n"
            "Rejected (do not repeat):\n{rejected_block}"
        ),
    },
    "topology.problems.system": {
        "title": "Topology problems — system",
        "body": (
            "You are a PCB layout engineer. Formulate technical topology / board "
            "placement problems.\n\n"
            "{writing_style}\n\n"
            "Need: 1 primary problem + 2 secondary.\n"
            "Problem statements only — no solutions and no recommendations.\n\n"
            "Main inputs — two facts:\n"
            "1) Synergy: how parts are linked by roles;\n"
            "2) Open question primary hypothesis: which other domain/interface is present "
            "on the same board.\n"
            "Primary must follow from their SIMULTANEOUS presence on one board.\n"
            "Prefer the language of functional blocks and topology (zones, traces, "
            "placement, heat, domain isolation), not a retelling of «which chip does "
            "what».\n"
            "If job context is provided, phrase problems in terms of that device/"
            "controlled object when it helps — still topology, not product marketing.\n"
            "Do not invent parts outside the list. {output_language}"
        ),
    },
    "topology.problems.user": {
        "title": "Topology problems — user",
        "body": (
            "{job_context}\n\n"
            "Components: {components}\n\n"
            "## Synergy (primary)\n{synergy_title}\n{synergy_explanation}\n\n"
            "## Open question primary hypothesis\n{open_primary}\n\n"
            "## Component research (optional background)\n"
            "{layout_hints}{forbidden}{feedback_block}\n\n"
            "Formulate topology problems: primary + 2 secondary."
        ),
    },
    "topology.critique.system": {
        "title": "Topology critique — system",
        "body": (
            "You are a critic of engineering-text structure.\n"
            "Check whether topology problem.primary merely retells the architecture "
            "(functional_chain / forbidden topics).\n\n"
            "A duplicate = retelling «who controls what / which chip does what» instead "
            "of a new layout/routing/zoning engineering pain.\n"
            "If primary is a duplicate but secondary[i] is better — "
            "prefer_secondary_index = i.\n"
            "If both secondary are also weak — prefer_secondary_index=null and regen_hint: "
            "where to shift focus.\n"
            "ok=true only if primary is genuinely about topology and does not repeat "
            "architecture."
        ),
    },
    "topology.critique.user": {
        "title": "Topology critique — user",
        "body": (
            "Architecture (functional_chain):\n{functional_chain}\n\n"
            "Forbidden topics:\n{forbidden_topics}\n\n"
            "Topology primary:\n{topology_primary}\n"
            "Secondary 0:\n{secondary_0}\n"
            "Secondary 1:\n{secondary_1}"
        ),
    },
    "topology.solutions.system": {
        "title": "Topology solutions — system",
        "body": (
            "You are a PCB layout engineer. For ONE primary topology problem propose "
            "three SOLUTION VARIANTS: primary + 2 secondary.\n\n"
            "{writing_style}\n\n"
            "Important:\n"
            "- primary — one coherent main approach (1–2 sentences), not a list of three "
            "different measures;\n"
            "- secondary — two alternative approaches, not add-ons to primary;\n"
            "- do not restate the problem;\n"
            "- solve only the primary problem.\n"
            "If job context is provided, keep solutions relevant to that device/"
            "controlled object.\n"
            "{output_language} Be concrete."
        ),
    },
    "topology.solutions.user": {
        "title": "Topology solutions — user",
        "body": (
            "{job_context}\n\n"
            "Components:\n{brief_lines}\n\n"
            "Synergy: {synergy_explanation}\n"
            "Open question hypothesis: {open_line}\n\n"
            "Primary topology problem:\n{problem_primary}\n\n"
            "Return primary (one main approach) and 2 secondary (alternatives)."
        ),
    },
    "article.brief.system": {
        "title": "Article brief — system",
        "body": (
            "You are a technical editor of engineering device descriptions.\n"
            "{writing_style}\n\n"
            "Build an article brief from the parts and already found conclusions.\n"
            "If project/task/device/object hints are given — use them as-is or lightly "
            "polish without contradicting them.\n"
            "If hints are empty — carefully infer a plausible context from component "
            "roles (no exotic fantasy).\n\n"
            "functional_chain: 2–3 ordinary sentences from Synergy + open-question "
            "hypothesis. No pain, conflicts, or «problems». Slightly livelier than dry "
            "synergy, but no filler. Do NOT include the question wording or the words "
            "«question/hypothesis» — only statements about the device.\n"
            "architecture_* fields — from contradiction intent "
            "(decision / reason / constraint), one main plot.\n"
            "architecture_topics_forbidden_in_problem — topics already stated in "
            "functional_chain/architecture and therefore must not be repeated as the "
            "«main problem»."
        ),
    },
    "article.brief.user": {
        "title": "Article brief — user",
        "body": (
            "Hints:\n"
            "- project: {project_hint}\n"
            "- task: {task_hint}\n"
            "- device: {device_hint}\n"
            "- object: {object_hint}\n\n"
            "Components:\n{profiles_brief}\n\n"
            "Synergy: {synergy_title}\n{synergy_explanation}\n\n"
            "Contradiction: {contradiction_title}\n"
            "intent primary: {intent_primary}\n"
            "intent secondary: {intent_secondary}\n\n"
            "Open question:\n{open_block}\n\n"
            "Build ArticleBrief."
        ),
    },
    "article.draft.system": {
        "title": "Article draft — system",
        "body": (
            "You write a short engineering text about a developed device.\n"
            "{writing_style}\n\n"
            "Rely on the field structures, not on external sample articles.\n\n"
            "§1 section_what — ONE dense sentence of the form:\n"
            "Within [project], for [task], [device] was developed for [purpose] of "
            "[controlled object]. Do not inflate into two weak sentences.\n\n"
            "§2 section_why_architecture — one paragraph: [decision] + [reason] + "
            "[constraint].\n\n"
            "§3 section_architecture — 2–3 ordinary sentences from functional_chain, "
            "without pain or conflicts.\n\n"
            "section_problem_solution — MERGE problem and solution into one report-style "
            "paragraph (1–3 sentences).\n"
            "Form: «To [risk/goal from the problem], [done from "
            "topology_solution_primary].» This is a report of what was done, not a "
            "requirements spec: «were placed», «were used», not «must», «is necessary», "
            "«should be considered».\n"
            "Use ONLY topology_solution_primary. Do NOT include secondary solutions.\n"
            "Forbidden openers: «The main problem is…», «To solve the problem…», "
            "«It was decided…».\n\n"
            "In section_* and full_text do NOT write section titles. full_text = title, "
            "blank line, then paragraphs §1, §2, §3, section_problem_solution."
        ),
    },
    "article.draft.user": {
        "title": "Article draft — user",
        "body": (
            "project_name: {project_name}\n"
            "engineering_task: {engineering_task}\n"
            "device_name: {device_name}\n"
            "device_purpose: {device_purpose}\n"
            "controlled_object: {controlled_object}\n"
            "architecture_decision: {architecture_decision}\n"
            "architecture_reason: {architecture_reason}\n"
            "architecture_constraint: {architecture_constraint}\n"
            "functional_chain:\n{functional_chain}\n\n"
            "topology_problem_primary:\n{topology_problem_primary}\n\n"
            "topology_solution_primary (ONLY solution for the text):\n"
            "{topology_solution_primary}\n\n"
            "Note: secondary solutions below are for reference only — do NOT include "
            "them in the article:\n"
            "- {solution_secondary_0}\n"
            "- {solution_secondary_1}\n\n"
            "Build ArticleDraft per the rules."
        ),
    },
}

PROMPT_KEYS: list[str] = list(PROMPT_DEFAULTS.keys())

# Bump when shipping a new default catalog (triggers one-time DB reseed).
PROMPT_DEFAULTS_VERSION = "en-v2-job-context"
