"""Tests for HITL choice helpers."""

from agent.hitl_logic import (
    _answers_by_id,
    _apply_choice_to_triple,
    _reorder_string_triple,
    _resolve_hitl_choice,
    apply_early_answers,
    build_early_questions,
)
from agent.models import (
    ComparisonResult,
    ContradictionPrimary,
    HypothesisTriple,
    Insight,
    OpenQuestion,
    PointBundle,
    ProbeResult,
    TopologyProblemSet,
)


def test_resolve_index_and_custom():
    opts = ["a", "b", "c"]
    assert _resolve_hitl_choice(opts, {"mode": "index", "index": 1}) == "b"
    assert _resolve_hitl_choice(opts, {"mode": "custom", "text": "свой"}) == "свой"
    assert _resolve_hitl_choice(opts, "2") == "b"
    assert _resolve_hitl_choice(opts, "свой текст") == "свой текст"


def test_reorder_triple():
    p, s = _reorder_string_triple("a", ["b", "c"], "c")
    assert p == "c"
    assert s == ["a", "b"]


def test_answers_by_id():
    qs = [{"id": "intent_hypothesis"}, {"id": "topology_problem"}]
    raw = {
        "answers": {
            "intent_hypothesis": {"mode": "index", "index": 0},
            "topology_problem": {"mode": "custom", "text": "x"},
        }
    }
    by = _answers_by_id(qs, raw)
    assert "intent_hypothesis" in by
    assert by["topology_problem"]["text"] == "x"


def test_apply_early_answers_updates_state():
    state = {
        "hitl": True,
        "comparison": ComparisonResult(
            components=["A", "B"],
            synergies=PointBundle(
                primary=Insight(title="s", explanation="e"),
                secondary=[
                    Insight(title="s2", explanation="e2"),
                    Insight(title="s3", explanation="e3"),
                ],
            ),
            contradiction=ContradictionPrimary(
                title="odd",
                intent_hypotheses=HypothesisTriple(
                    primary="цель A", secondary=["цель B", "цель C"]
                ),
            ),
        ),
        "open_questions": ProbeResult(
            selected=OpenQuestion(
                target_part="ISO",
                question="Между чем?",
                missing_slot="between_domains",
                source_claim="x",
                quality=5,
                why_quality="y",
                from_fallback=False,
                hypotheses=HypothesisTriple(
                    primary="RS-485", secondary=["d1", "d2"]
                ),
            ),
            candidates=[],
            notes="",
        ),
        "topology_problems": TopologyProblemSet(
            primary="проблема A", secondary=["проблема B", "проблема C"]
        ),
    }
    qs = build_early_questions(state)
    assert len(qs) == 3
    updates = apply_early_answers(
        state,
        {
            "answers": {
                "intent_hypothesis": {"mode": "index", "index": 1},
                "open_question_hypothesis": {"mode": "custom", "text": "своя"},
                "topology_problem": {"mode": "index", "index": 2},
            }
        },
    )
    assert updates["comparison"].contradiction.intent_hypotheses.primary == "цель B"
    assert updates["open_questions"].selected.hypotheses.primary == "своя"
    assert updates["topology_problems"].primary == "проблема C"
    assert updates["hitl_early_applied"] is True


def test_apply_choice_to_triple():
    p, s = _apply_choice_to_triple("a", ["b", "c"], {"mode": "index", "index": 0})
    assert p == "a"
    assert set(s) == {"b", "c"}
