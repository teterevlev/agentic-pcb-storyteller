"""Hint presets on create_job."""

from pathlib import Path

from agent import db


def test_create_job_records_hints(tmp_path: Path):
    path = tmp_path / "h.db"
    db.create_job(
        ["A", "B"],
        project_hint="proj1",
        task_hint="task1",
        device_hint="dev1",
        object_hint="obj1",
        auto=True,
        path=path,
    )
    last = db.get_last_hints(path=path)
    assert last["project_hint"] == "proj1"
    assert last["device_hint"] == "dev1"
    presets = db.list_hint_presets(path=path)
    assert len(presets) == 1
    assert presets[0]["use_count"] == 1

    db.create_job(
        ["C"],
        project_hint="proj1",
        task_hint="task1",
        device_hint="dev1",
        object_hint="obj1",
        path=path,
    )
    presets = db.list_hint_presets(path=path)
    assert len(presets) == 1
    assert presets[0]["use_count"] == 2

    db.create_job(
        ["D"],
        project_hint="other",
        task_hint="",
        device_hint="",
        object_hint="",
        path=path,
    )
    assert len(db.list_hint_presets(path=path)) == 2
    assert db.get_last_hints(path=path)["project_hint"] == "other"
