"""HITL helpers without LangGraph interrupt."""

from __future__ import annotations

from agent.models import GraphState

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



def build_early_questions(state: GraphState) -> list[dict]:
    """Собрать вопросы 1–3 из текущего state (без interrupt)."""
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
    return questions


def build_solution_question(state: GraphState) -> dict | None:
    solutions = state.get("topology_solutions")
    if solutions is None:
        return None
    problem = ""
    if state.get("topology_problems"):
        problem = state["topology_problems"].primary
    return _choice_question(
        kind="topology_solution",
        title="4. Основное решение топологической проблемы",
        prompt=(
            "Выберите основное решение для статьи. "
            "Введите номер варианта или свой текст."
        ),
        primary=solutions.primary,
        secondary=solutions.secondary,
        extra={"problem": problem},
    )


def apply_early_answers(state: GraphState, answers: object) -> dict:
    """Применить ответы на вопросы 1–3 к state-полям."""
    from agent.models import HypothesisTriple, TopologyProblemSet

    questions = build_early_questions(state)
    by_id = _answers_by_id(questions, answers)
    updates: dict = {"hitl_early_applied": True}

    comparison = state.get("comparison")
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

    probe = state.get("open_questions")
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

    problems = state.get("topology_problems")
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


def apply_solution_answer(state: GraphState, choice: object) -> dict:
    from agent.models import TopologySolutionSet

    solutions = state.get("topology_solutions")
    if solutions is None:
        return {}
    primary, secondary = _apply_choice_to_triple(
        solutions.primary, solutions.secondary, choice
    )
    return {
        "topology_solutions": TopologySolutionSet(
            primary=primary,
            secondary=secondary,
        )
    }
