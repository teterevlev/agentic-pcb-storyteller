"""SQLite CRUD tests."""

from pathlib import Path

from agent import db


def test_job_lifecycle(tmp_path: Path):
    path = tmp_path / "t.db"
    job = db.create_job(
        ["L297", "L298"],
        project_hint="proj",
        auto=False,
        path=path,
    )
    assert job.status == "queued"
    assert job.output_lang == "en"
    claimed = db.claim_next_queued_job(path=path)
    assert claimed is not None
    assert claimed.id == job.id
    assert claimed.status == "running"
    assert db.claim_next_queued_job(path=path) is None

    db.save_artifact(job.id, "report", "hello", path=path)
    assert db.get_artifact(job.id, "report", path=path) == "hello"

    db.update_job(job.id, status="done", path=path)
    got = db.get_job(job.id, path=path)
    assert got is not None
    assert got.status == "done"


def test_adjacent_job_ids(tmp_path: Path):
    path = tmp_path / "adj.db"
    a = db.create_job(["A"], path=path)
    b = db.create_job(["B"], path=path)
    c = db.create_job(["C"], path=path)
    jobs = db.list_jobs(path=path)
    assert [j.id for j in jobs] == [c.id, b.id, a.id]

    assert db.get_adjacent_job_ids(c.id, path=path) == (None, b.id)
    assert db.get_adjacent_job_ids(b.id, path=path) == (c.id, a.id)
    assert db.get_adjacent_job_ids(a.id, path=path) == (b.id, None)
    assert db.get_adjacent_job_ids("missing", path=path) == (None, None)


def test_job_default_output_lang(tmp_path: Path):
    path = tmp_path / "lang.db"
    job = db.create_job(["A"], path=path)
    assert job.output_lang == "en"
    ru = db.create_job(["B"], output_lang="ru", path=path)
    assert ru.output_lang == "ru"
    got = db.get_job(ru.id, path=path)
    assert got is not None
    assert got.output_lang == "ru"


def test_output_lang_migration(tmp_path: Path):
    """Old DB without output_lang gets the column on ensure_db."""
    import sqlite3

    path = tmp_path / "old.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.execute(
            """
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                part_numbers_json TEXT NOT NULL,
                project_hint TEXT NOT NULL DEFAULT '',
                task_hint TEXT NOT NULL DEFAULT '',
                device_hint TEXT NOT NULL DEFAULT '',
                object_hint TEXT NOT NULL DEFAULT '',
                auto INTEGER NOT NULL DEFAULT 0,
                state_json TEXT,
                error TEXT,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO jobs (
                id, status, part_numbers_json, auto, created_at, updated_at
            ) VALUES ('j1', 'queued', '["A"]', 0, 1.0, 1.0)
            """
        )
    db.ensure_db(path)
    job = db.get_job("j1", path=path)
    assert job is not None
    assert job.output_lang == "en"


def test_prompt_catalog_version_reseed(tmp_path: Path):
    from agent.prompts.defaults import PROMPT_DEFAULTS

    path = tmp_path / "reseed.db"
    db.ensure_db(path)
    db.upsert_prompt(
        "research.system",
        title="t",
        body="OLD RUSSIAN BODY",
        path=path,
    )
    # Same version: custom body kept
    db.seed_prompts(path)
    assert db.get_prompt_body("research.system", path=path) == "OLD RUSSIAN BODY"

    # Simulate catalog bump
    with db.connect(path) as conn:
        conn.execute(
            "UPDATE app_settings SET value = ? WHERE key = ?",
            ("old-version", "prompts_defaults_version"),
        )
    db.seed_prompts(path)
    body = db.get_prompt_body("research.system", path=path)
    assert body == PROMPT_DEFAULTS["research.system"]["body"]
    assert "You are a senior electronics engineer" in (body or "")


def test_questions_answer(tmp_path: Path):
    path = tmp_path / "t.db"
    job = db.create_job(["A", "B"], path=path)
    created = db.enqueue_questions(
        job.id,
        [
            {
                "kind": "intent_hypothesis",
                "title": "1",
                "prompt": "pick",
                "options": ["x", "y", "z"],
            }
        ],
        context={"job_id": job.id, "part_numbers": ["A", "B"]},
        path=path,
    )
    assert len(created) == 1
    pending = db.list_pending_questions(path=path)
    assert len(pending) == 1
    answered = db.answer_question(created[0].id, index=2, path=path)
    assert answered.status == "answered"
    assert answered.answer_text == "y"
    assert answered.answer_mode == "index"
    assert db.list_pending_questions(path=path) == []

    custom = db.enqueue_questions(
        job.id,
        [{"kind": "topology_solution", "title": "4", "prompt": "p", "options": ["s1", "s2", "s3"]}],
        path=path,
    )
    ans = db.answer_question(custom[0].id, text="своё решение", path=path)
    assert ans.answer_mode == "custom"
    assert ans.answer_text == "своё решение"


def test_resumable_jobs(tmp_path: Path):
    path = tmp_path / "t.db"
    job = db.create_job(["A", "B"], path=path)
    db.update_job(job.id, status="waiting_hitl", state={"x": 1}, path=path)
    qs = db.enqueue_questions(
        job.id,
        [{"kind": "intent_hypothesis", "title": "t", "prompt": "p", "options": ["a", "b", "c"]}],
        batch_id="batch1",
        path=path,
    )
    assert db.find_resumable_jobs(path=path) == []
    db.answer_question(qs[0].id, index=1, path=path)
    resumable = db.find_resumable_jobs(path=path)
    assert len(resumable) == 1
    assert resumable[0].id == job.id


def test_answers_as_hitl_payload(tmp_path: Path):
    path = tmp_path / "t.db"
    job = db.create_job(["A"], path=path)
    qs = db.enqueue_questions(
        job.id,
        [
            {"kind": "intent_hypothesis", "title": "t", "prompt": "p", "options": ["a", "b"]},
            {"kind": "topology_problem", "title": "t2", "prompt": "p", "options": ["p1", "p2"]},
        ],
        path=path,
    )
    db.answer_question(qs[0].id, index=1, path=path)
    db.answer_question(qs[1].id, text="custom p", path=path)
    answered = [q for q in db.questions_for_job(job.id, path=path) if q.status == "answered"]
    payload = db.answers_as_hitl_payload(answered)
    assert payload["answers"]["intent_hypothesis"]["mode"] == "index"
    assert payload["answers"]["topology_problem"]["text"] == "custom p"
