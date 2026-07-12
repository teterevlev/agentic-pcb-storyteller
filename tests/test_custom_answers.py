"""Custom HITL answers archive."""

from pathlib import Path

from agent import db


def test_archive_on_custom_answer(tmp_path: Path):
    path = tmp_path / "a.db"
    job = db.create_job(
        ["L297"],
        project_hint="Robot",
        task_hint="Drive",
        device_hint="Mod",
        object_hint="Wheel",
        path=path,
    )
    qs = db.enqueue_questions(
        job.id,
        [
            {
                "kind": "topology_problem",
                "title": "3. Problem",
                "prompt": "pick",
                "options": ["a", "b", "c"],
                "source": {"synergy": "MCU → driver"},
            }
        ],
        path=path,
    )
    db.answer_question(qs[0].id, text="keep isolation zones apart", path=path)
    items = db.list_custom_answers(path=path)
    assert len(items) == 1
    assert items[0].answer_text == "keep isolation zones apart"
    assert items[0].project_hint == "Robot"
    assert items[0].part_numbers == ["L297"]
    assert items[0].source.get("synergy") == "MCU → driver"

    # index answers are not archived
    qs2 = db.enqueue_questions(
        job.id,
        [{"kind": "intent_hypothesis", "title": "1", "prompt": "p", "options": ["x", "y"]}],
        path=path,
    )
    db.answer_question(qs2[0].id, index=1, path=path)
    assert len(db.list_custom_answers(path=path)) == 1


def test_archive_survives_restart(tmp_path: Path):
    path = tmp_path / "r.db"
    job = db.create_job(["A"], path=path)
    qs = db.enqueue_questions(
        job.id,
        [{"kind": "intent_hypothesis", "title": "1", "prompt": "p", "options": ["a", "b"]}],
        path=path,
    )
    db.answer_question(qs[0].id, text="compatibility with legacy module", path=path)
    db.restart_job(job.id, path=path)
    assert db.list_pending_questions(path=path) == []
    items = db.list_custom_answers(path=path)
    assert len(items) == 1
    assert "legacy" in items[0].answer_text


def test_backfill_custom_answers(tmp_path: Path):
    path = tmp_path / "b.db"
    job = db.create_job(["A"], path=path)
    qs = db.enqueue_questions(
        job.id,
        [{"kind": "intent_hypothesis", "title": "1", "prompt": "p", "options": ["a", "b"]}],
        path=path,
    )
    # Insert answered custom without going through answer_question archive path
    with db.connect(path) as conn:
        conn.execute(
            """
            UPDATE questions SET status='answered', answer_mode='custom',
              answer_text='manual backfill', answered_at=1.0
            WHERE id=?
            """,
            (qs[0].id,),
        )
        conn.execute("DELETE FROM hitl_custom_answers")
    n = db.backfill_custom_answers(path)
    assert n == 1
    assert db.backfill_custom_answers(path) == 0  # idempotent
    items = db.list_custom_answers(path=path)
    assert items[0].answer_text == "manual backfill"
