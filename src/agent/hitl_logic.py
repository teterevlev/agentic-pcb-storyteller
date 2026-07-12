"""HITL helpers without LangGraph interrupt."""

from __future__ import annotations

from agent.models import GraphState

def _hitl_enabled(state: GraphState) -> bool:
    return bool(state.get("hitl"))


def _resolve_hitl_choice(options: list[str], choice: object) -> str:
    """Parse HITL answer: option index or custom text."""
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
    """Move chosen to primary; put the other two in secondary."""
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
    """Single HITL question: options plus metadata."""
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
    """Map batch-interrupt answers to question ids."""
    if isinstance(answers, dict) and "answers" in answers:
        answers = answers["answers"]
    if isinstance(answers, dict):
        # {id: choice} or already parsed values
        return answers
    if isinstance(answers, list):
        out: dict[str, object] = {}
        for q, ans in zip(questions, answers, strict=False):
            out[str(q["id"])] = ans
        return out
    raise ValueError(f"unexpected batch answers: {type(answers)!r}")



def build_early_questions(state: GraphState) -> list[dict]:
    """Build questions 1–3 from current state (no interrupt)."""
    questions: list[dict] = []
    comparison = state.get("comparison")
    if comparison is not None:
        h = comparison.contradiction.intent_hypotheses
        questions.append(
            _choice_question(
                kind="intent_hypothesis",
                title="1. BOM integration intent hypothesis",
                prompt=(
                    "Choose the primary hypothesis: why the BOM was assembled this way. "
                    "Enter an option number or custom text."
                ),
                primary=h.primary,
                secondary=h.secondary,
                extra={
                    "source": {
                        "contradiction": comparison.contradiction.title,
                        "synergy": comparison.synergies.primary.explanation,
                    }
                },
            )
        )

    probe = state.get("open_questions")
    if probe is not None and probe.selected is not None:
        q = probe.selected
        questions.append(
            _choice_question(
                kind="open_question_hypothesis",
                title="2. Open-question answer hypothesis",
                prompt=(
                    f"Question: {q.question}\n"
                    "Choose the primary answer hypothesis. "
                    "Enter an option number or custom text."
                ),
                primary=q.hypotheses.primary,
                secondary=q.hypotheses.secondary,
                extra={
                    "source": {
                        "target_part": q.target_part,
                        "open_question": q.question,
                        "missing_slot": q.missing_slot,
                        "source_claim": q.source_claim,
                    }
                },
            )
        )

    problems = state.get("topology_problems")
    if problems is not None:
        synergy_text = ""
        open_hyp = ""
        if comparison is not None:
            synergy_text = comparison.synergies.primary.explanation
        if probe is not None and probe.selected is not None:
            open_hyp = probe.selected.hypotheses.primary
        questions.append(
            _choice_question(
                kind="topology_problem",
                title="3. Primary topology problem",
                prompt=(
                    "Choose the primary routing/topology problem. "
                    "Enter an option number or custom text."
                ),
                primary=problems.primary,
                secondary=problems.secondary,
                extra={
                    "source": {
                        "synergy": synergy_text,
                        "open_question_hypothesis": open_hyp,
                    }
                },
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
        title="4. Primary topology solution",
        prompt=(
            "Choose the primary solution for the article. "
            "Enter an option number or custom text."
        ),
        primary=solutions.primary,
        secondary=solutions.secondary,
        extra={
            "source": {
                "topology_problem": problem,
            }
        },
    )


def apply_early_answers(state: GraphState, answers: object) -> dict:
    """Apply answers to questions 1–3 to state fields."""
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
