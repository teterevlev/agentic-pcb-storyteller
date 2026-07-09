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

