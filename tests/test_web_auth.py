"""Web auth and routes (no LLM)."""

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WEB_PASSWORD", "secret")
    monkeypatch.setenv("WEB_SESSION_SECRET", "test-secret-key-32chars!!")
    monkeypatch.setenv("PCB_DB", str(tmp_path / "web.db"))
    # reload app modules bound to env
    import importlib

    import agent.web.app as app_mod
    import agent.web.auth as auth_mod

    importlib.reload(auth_mod)
    importlib.reload(app_mod)
    app_mod.DB_PATH = tmp_path / "web.db"
    with TestClient(app_mod.app) as c:
        yield c


def _login(client: TestClient):
    r = client.post("/login", data={"password": "secret"}, follow_redirects=False)
    assert r.status_code == 303


def test_login_required(client: TestClient):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303
    assert "/login" in r.headers["location"]


def test_login_ok(client: TestClient):
    r = client.post("/login", data={"password": "secret"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/"
    r2 = client.get("/")
    assert r2.status_code == 200
    assert b"Jobs" in r2.content


def test_login_bad(client: TestClient):
    r = client.post("/login", data={"password": "nope"})
    assert r.status_code == 401


def test_submit_job_and_prompts(client: TestClient, monkeypatch):
    _login(client)
    monkeypatch.setattr("agent.web.app.spawn_worker", lambda p: None)
    r = client.post(
        "/jobs/new",
        data={
            "part_numbers": "L297 L298",
            "project": "P",
            "task": "T",
            "device": "D",
            "object_hint": "O",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "/jobs/" in r.headers["location"]

    r2 = client.get("/prompts")
    assert r2.status_code == 200
    assert b"research.system" in r2.content

    r3 = client.get("/prompts/research.system")
    assert r3.status_code == 200
    r4 = client.post(
        "/prompts/research.system",
        data={"body": "NEW SYS", "action": "save"},
        follow_redirects=False,
    )
    assert r4.status_code == 303
    r5 = client.get("/prompts/research.system")
    assert b"NEW SYS" in r5.content


def test_csv_bulk_import(client: TestClient, monkeypatch):
    from agent import db
    import agent.web.app as app_mod

    _login(client)
    monkeypatch.setattr("agent.web.app.spawn_worker", lambda p: None)
    csv_body = (
        "Part numbers (space separated),HITL,Project,task,device,controlled object\n"
        "L297 L298,0,Robot,Pos,Mod,Wheel\n"
        "A B,yes,P2,T2,D2,O2\n"
    )
    r = client.post(
        "/jobs/new/csv",
        data={
            "csv_text": csv_body,
            "delimiter": "comma",
            "output_lang": "en",
        },
        follow_redirects=False,
    )
    assert r.status_code == 200
    assert b"Created 2 jobs" in r.content
    jobs = db.list_jobs(path=app_mod.DB_PATH)
    assert len(jobs) == 2
    by_parts = {tuple(j.part_numbers): j for j in jobs}
    assert by_parts[("L297", "L298")].auto is True
    assert by_parts[("L297", "L298")].project_hint == "Robot"
    assert by_parts[("A", "B")].auto is False
    assert by_parts[("A", "B")].object_hint == "O2"
