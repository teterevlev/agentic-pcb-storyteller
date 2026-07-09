"""Worker flow with mocked pipeline stages."""

from pathlib import Path
from unittest.mock import patch

from agent import db
from agent.models import (
    ArticleBrief,
    ArticleDraft,
    ComparisonResult,
    ContradictionPrimary,
    HypothesisTriple,
    Insight,
    PointBundle,
    ProbeResult,
    TopologyProblemSet,
    TopologySolutionSet,
)
from agent.worker import process_once


def _fake_state_after_early(**kwargs):
    base = {
        "part_numbers": ["L297", "L298"],
        "project_hint": "",
        "task_hint": "",
        "device_hint": "",
        "object_hint": "",
        "hitl": True,
        "hitl_early_applied": False,
        "profiles": [],
        "comparison": ComparisonResult(
            components=["L297", "L298"],
            synergies=PointBundle(
                primary=Insight(title="syn", explanation="chain"),
                secondary=[
                    Insight(title="s2", explanation="e2"),
                    Insight(title="s3", explanation="e3"),
                ],
            ),
            contradiction=ContradictionPrimary(
                title="odd BOM",
                intent_hypotheses=HypothesisTriple(
                    primary="compat", secondary=["proto", "stock"]
                ),
            ),
        ),
        "open_questions": ProbeResult(selected=None, candidates=[], notes=""),
        "article_brief": ArticleBrief(
            project_name="p",
            engineering_task="t",
            device_name="d",
            device_purpose="purp",
            controlled_object="obj",
            architecture_decision="dec",
            architecture_reason="reason",
            architecture_constraint="c",
            functional_chain="chain text",
            architecture_topics_forbidden_in_problem=["a", "b"],
        ),
        "topology_problems": TopologyProblemSet(
            primary="noise", secondary=["heat", "length"]
        ),
        "topology_solutions": None,
        "topology_feedback": "",
        "topology_regen_count": 0,
        "article": None,
        "report": "",
    }
    base.update(kwargs)
    return base


def test_worker_hitl_then_done(tmp_path: Path):
    path = tmp_path / "w.db"
    job = db.create_job(["L297", "L298"], path=path)

    with patch("agent.worker.initial_state") as ini, patch(
        "agent.worker.run_until_early_hitl"
    ) as early, patch("agent.worker.early_questions_for_state") as eqs:
        st = _fake_state_after_early()
        ini.return_value = st
        early.return_value = st
        eqs.return_value = [
            {
                "kind": "intent_hypothesis",
                "title": "1",
                "prompt": "p",
                "options": ["compat", "proto", "stock"],
            },
            {
                "kind": "topology_problem",
                "title": "3",
                "prompt": "p",
                "options": ["noise", "heat", "length"],
            },
        ]
        assert process_once(path) is True

    job = db.get_job(job.id, path=path)
    assert job is not None
    assert job.status == "waiting_hitl"
    pending = db.list_pending_questions(path=path)
    assert len(pending) == 2

    for q in pending:
        db.answer_question(q.id, index=1, path=path)

    sol_state = _fake_state_after_early(
        hitl_early_applied=True,
        topology_solutions=TopologySolutionSet(
            primary="place close", secondary=["shield", "plane"]
        ),
    )

    with patch("agent.worker.apply_early_and_continue_to_solution_q") as cont, patch(
        "agent.worker.solution_question_for_state"
    ) as sq:
        cont.return_value = sol_state
        sq.return_value = {
            "kind": "topology_solution",
            "title": "4",
            "prompt": "pick",
            "options": ["place close", "shield", "plane"],
        }
        assert process_once(path) is True

    job = db.get_job(job.id, path=path)
    assert job.status == "waiting_hitl"
    pending = db.list_pending_questions(path=path)
    assert len(pending) == 1
    assert pending[0].step == "topology_solution"
    db.answer_question(pending[0].id, index=1, path=path)

    done_state = dict(sol_state)
    done_state["article"] = ArticleDraft(
        title="T",
        section_what="w",
        section_why_architecture="y",
        section_architecture="a",
        section_problem_solution="ps",
        full_text="FULL\n",
    )
    done_state["report"] = "REPORT\n"

    with patch("agent.worker.finish_after_solution") as fin:
        fin.return_value = done_state
        assert process_once(path) is True

    job = db.get_job(job.id, path=path)
    assert job.status == "done"
    assert db.get_artifact(job.id, "report", path=path) == "REPORT\n"


def test_worker_auto(tmp_path: Path):
    path = tmp_path / "a.db"
    job = db.create_job(["A", "B"], auto=True, path=path)
    done = _fake_state_after_early(
        hitl=False,
        topology_solutions=TopologySolutionSet(
            primary="s", secondary=["s2", "s3"]
        ),
        article=ArticleDraft(
            title="T",
            section_what="w",
            section_why_architecture="y",
            section_architecture="a",
            section_problem_solution="ps",
            full_text="ART\n",
        ),
        report="R\n",
    )
    with patch("agent.worker.initial_state") as ini, patch(
        "agent.worker.run_auto"
    ) as auto:
        ini.return_value = {"part_numbers": ["A", "B"], "hitl": False}
        auto.return_value = done
        assert process_once(path) is True
    job = db.get_job(job.id, path=path)
    assert job is not None
    assert job.status == "done"
