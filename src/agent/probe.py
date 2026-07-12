"""Probe unsaturated relational claims."""

from __future__ import annotations

import re

from agent.compare import _contradiction_blob, _contradiction_touched_parts, _insight_blob
from agent.llm import MIN_QUESTION_QUALITY, probe_model
from agent.models import (
    ComponentProfile,
    GraphState,
    HypothesisCandidate,
    HypothesisCandidateSet,
    HypothesisTriple,
    HypothesisVerdictSet,
    OpenQuestion,
    ProbeResult,
)
from agent.prompts import render
from agent.research import _format_profile, _ordered_profiles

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

# Known interface/protocol classes: a hypothesis must not introduce
# such tokens if they are absent from the TARGET profile.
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
    """Extract known interface/protocol tokens from text."""
    low = text.lower().replace("²", "2")
    compact = re.sub(r"\s+", "", low)
    found: set[str] = set()
    for raw in _INTERFACE_VOCAB:
        norm = _normalize_iface(raw)
        needle = raw.lower().replace("²", "2")
        if needle in low or needle.replace("-", "") in compact.replace("-", ""):
            found.add(norm)
        # standalone word "can" — vocab already avoids false positives inside English words
    # also match RS-485 with various hyphen styles
    for m in re.finditer(r"rs[\s\-]?(\d{3})", low):
        found.add(f"rs-{m.group(1)}")
    return found


def _purpose_anchors(text: str) -> set[str]:
    """Extract non-trivial anchors from purpose/type (protocols, buses, roles)."""
    # Priority: concrete interfaces from the vocabulary.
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
    """Interfaces mentioned in the hypothesis that are absent from the TARGET profile."""
    mentioned = _extract_interface_tokens(hypothesis)
    if not mentioned:
        return set()
    if not allowed:
        # if the profile lists no known interfaces —
        # forbid introducing any from the vocabulary (otherwise the model invents CAN/USB/...)
        return mentioned
    return {m for m in mentioned if m not in allowed}


def _ground_hypotheses_for_question(
    question: OpenQuestion,
    target_profile: ComponentProfile,
    all_profiles: list[ComponentProfile],
    *,
    job_context: str = "",
) -> HypothesisTriple:
    """Generate hypotheses strictly grounded in target type/purpose."""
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
                "content": render("probe.hyp_gen.system"),
            },
            {
                "role": "user",
                "content": render(
                    "probe.hyp_gen.user",
                    job_context=job_context,
                    question=question.question,
                    missing_slot=question.missing_slot,
                    source_claim=question.source_claim,
                    target_brief=target_brief,
                    others_brief=others_brief,
                ),
            },
        ]
    )

    # Independent critic: re-check each hypothesis against TARGET purpose.
    critic = probe_model.with_structured_output(HypothesisVerdictSet)
    hypotheses_block = "\n".join(
        f"{i}. {h.text}\n"
        f"   self_grounds: {h.grounds_in_profile}\n"
        f"   self_compatible: {h.compatible_with_profile}"
        for i, h in enumerate(raw.items, 1)
    )
    verdicts = critic.invoke(
        [
            {
                "role": "system",
                "content": render("probe.hyp_critic.system"),
            },
            {
                "role": "user",
                "content": render(
                    "probe.hyp_critic.user",
                    target_brief=target_brief,
                    others_brief=others_brief,
                    hypotheses_block=hypotheses_block,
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
        # Deterministic anchor from TARGET purpose: if anchors exist —
        # the hypothesis must preserve them (universal, not domain-specific).
        if ok and target_anchors and not _hypothesis_preserves_anchors(
            h.text, target_anchors
        ):
            ok = False
            rejected.append(
                f"{h.text} [lost TARGET purpose anchor: {', '.join(sorted(target_anchors))}]"
            )
        # Forbid invented interfaces/protocols absent from the TARGET profile.
        invented = _hypothesis_invents_interfaces(h.text, allowed_ifaces)
        if ok and invented:
            ok = False
            rejected.append(
                f"{h.text} [invented interfaces outside TARGET profile: "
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

    # Top up only from compatible formulations.
    refill = probe_model.with_structured_output(HypothesisTriple)
    rejected_block = "\n".join(f"- {x}" for x in rejected) or "none"
    kept_block = (
        "\n".join(
            f"- {h.text} (grounds: {h.grounds_in_profile})" for h in compatible
        )
        or "none"
    )
    anchors_line = (
        f"TARGET purpose anchors (required in hypotheses): {', '.join(sorted(target_anchors))}"
        if target_anchors
        else "No explicit purpose anchors — rely on type/purpose as a whole."
    )
    allowed_line = (
        f"Allowed interfaces/protocols from TARGET profile: "
        f"{', '.join(sorted(allowed_ifaces)) if allowed_ifaces else 'none explicit — do not invent CAN/USB/Ethernet/etc.'}"
    )
    forced = refill.invoke(
        [
            {
                "role": "system",
                "content": render("probe.hyp_refill.system"),
            },
            {
                "role": "user",
                "content": render(
                    "probe.hyp_refill.user",
                    job_context=job_context,
                    question=question.question,
                    target_brief=target_brief,
                    anchors_line=anchors_line,
                    allowed_line=allowed_line,
                    others_brief=others_brief,
                    kept_block=kept_block,
                    rejected_block=rejected_block,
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

    # Final deterministic filter on refill output.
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
    """Find underspecified relational claims and select the best question."""
    from agent.context import job_context_from_state

    comparison = state["comparison"]
    if comparison is None:
        return {
            "open_questions": ProbeResult(
                selected=None,
                candidates=[],
                notes="No comparison — probing skipped.",
            )
        }

    profiles = _ordered_profiles(state)
    profiles_by_pn = {p.part_number: p for p in profiles}
    touched = _contradiction_touched_parts(comparison)
    untouched = [pn for pn in comparison.components if pn not in touched]
    job_context = job_context_from_state(state)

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
                "content": render("probe.main.system"),
            },
            {
                "role": "user",
                "content": render(
                    "probe.main.user",
                    job_context=job_context,
                    components=", ".join(comparison.components),
                    touched=", ".join(sorted(touched)) or "—",
                    untouched=", ".join(untouched) or "—",
                    min_quality=MIN_QUESTION_QUALITY,
                    relational_hints="; ".join(relational_hints) or "none explicit",
                    synergy_text=synergy_text,
                    contradiction_text=contradiction_text,
                    profiles_text=profiles_text,
                ),
            },
        ]
    )

    # Post-filter: reject selected below threshold; fix target_part.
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
                    + f" | selected cleared: quality < {MIN_QUESTION_QUALITY}."
                ).strip(" |")

    if selected is None and cleaned:
        best = max(cleaned, key=lambda q: (q.quality, q.target_part in untouched))
        if best.quality >= MIN_QUESTION_QUALITY:
            if best.target_part in untouched:
                best.from_fallback = True
            selected = best

    if selected is not None and selected.target_part not in profiles_by_pn:
        selected = None

    # Final hypotheses: separate grounding in TARGET profile.
    if selected is not None:
        target = profiles_by_pn[selected.target_part]
        selected.hypotheses = _ground_hypotheses_for_question(
            selected, target, profiles, job_context=job_context
        )
        probe.notes = (
            (probe.notes or "")
            + " | hypotheses grounded in target type/purpose."
        ).strip(" |")

    probe.candidates = cleaned[:6]
    probe.selected = selected
    return {"open_questions": probe}

