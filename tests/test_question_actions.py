"""Question cancel / restart / payload helpers."""

from pathlib import Path

from agent import db
from agent.web.question_actions import _question_payload


def test_cancel_job_deletes_questions(tmp_path: Path):
    path = tmp_path / "c.db"
    job = db.create_job(["A", "B"], project_hint="P", path=path)
    qs = db.enqueue_questions(
        job.id,
        [
            {"kind": "intent_hypothesis", "title": "1", "prompt": "p", "options": ["a", "b", "c"]},
            {"kind": "topology_problem", "title": "3", "prompt": "p", "options": ["x", "y", "z"]},
        ],
        path=path,
    )
    assert len(db.list_pending_questions(path=path)) == 2
    deleted = db.cancel_job(job.id, path=path)
    assert set(deleted) == {qs[0].id, qs[1].id}
    assert db.list_pending_questions(path=path) == []
    got = db.get_job(job.id, path=path)
    assert got is not None
    assert got.status == "cancelled"


def test_restart_job_requeues(tmp_path: Path):
    path = tmp_path / "r.db"
    job = db.create_job(["A"], path=path)
    db.enqueue_questions(
        job.id,
        [{"kind": "intent_hypothesis", "title": "1", "prompt": "p", "options": ["a", "b"]}],
        path=path,
    )
    db.update_job(job.id, status="waiting_hitl", state={"x": 1}, path=path)
    db.save_artifact(job.id, "report", "old", path=path)
    deleted = db.restart_job(job.id, path=path)
    assert len(deleted) == 1
    got = db.get_job(job.id, path=path)
    assert got is not None
    assert got.status == "queued"
    assert got.state is None
    assert db.get_artifact(job.id, "report", path=path) is None
    assert db.list_pending_questions(path=path) == []


def test_question_payload_source_and_legacy(tmp_path: Path):
    path = tmp_path / "p.db"
    job = db.create_job(
        ["L297", "STM32"],
        project_hint="Robot",
        task_hint="Drive",
        device_hint="Module",
        object_hint="Wheel",
        path=path,
    )
    qs = db.enqueue_questions(
        job.id,
        [
            {
                "kind": "topology_problem",
                "title": "3",
                "prompt": "pick",
                "options": ["a", "b", "c"],
                "source": {
                    "synergy": "MCU → L297",
                    "open_question_hypothesis": "ISO between domains",
                },
            }
        ],
        path=path,
    )
    payload = _question_payload(qs[0], job)
    assert payload["job"]["project_hint"] == "Robot"
    assert payload["job"]["part_numbers"] == ["L297", "STM32"]
    assert payload["source"]["synergy"] == "MCU → L297"
    assert "contradiction" not in payload["source"]

    # legacy context without source
    qs2 = db.enqueue_questions(
        job.id,
        [
            {
                "kind": "intent_hypothesis",
                "title": "1",
                "prompt": "p",
                "options": ["a", "b", "c"],
                "contradiction_title": "legacy vs capable",
                "synergy": "roles",
            }
        ],
        path=path,
    )
    # Simulate old worker base context merge
    db.update_question_content(
        qs2[0].id,
        context={
            "contradiction_title": "legacy vs capable",
            "synergy": "roles",
            "project_hint": "Robot",
        },
        path=path,
    )
    q2 = db.get_question(qs2[0].id, path=path)
    assert q2 is not None
    payload2 = _question_payload(q2, job)
    assert payload2["source"]["contradiction"] == "legacy vs capable"
    assert payload2["source"]["synergy"] == "roles"
