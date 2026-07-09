"""UI spawn helper tests."""

from pathlib import Path
from unittest.mock import MagicMock, patch

from agent import db
from agent.ui import cmd_answer, cmd_submit, spawn_worker


def test_spawn_worker_popen(tmp_path: Path):
    db_path = tmp_path / "x.db"
    with patch("agent.ui.subprocess.Popen") as popen, patch("agent.ui.time.sleep"):
        spawn_worker(db_path)
        assert popen.called
        args = popen.call_args[0][0]
        assert "-m" in args
        assert "agent.worker" in args


def test_submit_spawns(tmp_path: Path):
    db_path = tmp_path / "s.db"
    args = MagicMock()
    args.db = db_path
    args.part_numbers = ["L297", "L298"]
    args.project = "p"
    args.task = ""
    args.device = ""
    args.object_hint = ""
    args.hitl = False
    with patch("agent.ui.spawn_worker") as sp:
        assert cmd_submit(args) == 0
        sp.assert_called_once()
    jobs = db.list_jobs(path=db_path)
    assert len(jobs) == 1
    assert jobs[0].auto is True


def test_submit_hitl_disables_auto(tmp_path: Path):
    db_path = tmp_path / "h.db"
    args = MagicMock()
    args.db = db_path
    args.part_numbers = ["L297"]
    args.project = ""
    args.task = ""
    args.device = ""
    args.object_hint = ""
    args.hitl = True
    with patch("agent.ui.spawn_worker") as sp:
        assert cmd_submit(args) == 0
        sp.assert_called_once()
    jobs = db.list_jobs(path=db_path)
    assert len(jobs) == 1
    assert jobs[0].auto is False


def test_answer_spawns(tmp_path: Path):
    db_path = tmp_path / "a.db"
    job = db.create_job(["A"], path=db_path)
    qs = db.enqueue_questions(
        job.id,
        [{"kind": "intent_hypothesis", "title": "t", "prompt": "p", "options": ["x", "y"]}],
        path=db_path,
    )
    args = MagicMock()
    args.db = db_path
    args.question_id = qs[0].id
    args.index = 1
    args.text = None
    with patch("agent.ui.spawn_worker") as sp:
        assert cmd_answer(args) == 0
        sp.assert_called_once()
    q = db.get_question(qs[0].id, path=db_path)
    assert q is not None
    assert q.status == "answered"
