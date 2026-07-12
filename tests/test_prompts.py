"""Prompt registry tests."""

from pathlib import Path

from agent import db
from agent.i18n import (
    DEFAULT_OUTPUT_LANG,
    normalize_output_lang,
    output_language_instruction,
    set_output_lang,
)
from agent.prompts import default_body, get, render, reset, save
from agent.prompts.defaults import PROMPT_DEFAULTS


def test_defaults_have_expected_keys():
    assert "research.system" in PROMPT_DEFAULTS
    assert "article.draft.user" in PROMPT_DEFAULTS
    assert "{part_number}" in PROMPT_DEFAULTS["research.user"]["body"]
    assert "{writing_style}" in PROMPT_DEFAULTS["article.brief.system"]["body"]


def test_job_context_in_compare_probe_topology():
    for key in (
        "compare.brainstorm.user",
        "compare.select.user",
        "probe.main.user",
        "probe.hyp_gen.user",
        "probe.hyp_refill.user",
        "topology.problems.user",
        "topology.solutions.user",
    ):
        assert "{job_context}" in PROMPT_DEFAULTS[key]["body"], key


def test_render_job_context(tmp_path: Path):
    from agent.context import format_job_context

    db.ensure_db(tmp_path / "t.db")
    ctx = format_job_context(
        project_hint="P",
        task_hint="T",
        device_hint="D",
        object_hint="O",
    )
    text = render(
        "compare.brainstorm.user",
        path=tmp_path / "t.db",
        job_context=ctx,
        part_list="A, B",
        profiles_text="profiles",
        output_lang="en",
    )
    assert "project: P" in text
    assert "{job_context}" not in text


def test_defaults_are_english():
    body = PROMPT_DEFAULTS["research.system"]["body"]
    assert "You are a senior electronics engineer" in body
    assert "{output_language}" in body
    assert "Ты " not in body


def test_render_placeholders(tmp_path: Path):
    db.ensure_db(tmp_path / "t.db")
    set_output_lang("en")
    text = render("research.user", path=tmp_path / "t.db", part_number="L297")
    assert "L297" in text
    assert "{part_number}" not in text
    assert "English" in text


def test_render_output_lang_ru(tmp_path: Path):
    path = tmp_path / "t.db"
    db.ensure_db(path)
    text = render("research.system", path=path, output_lang="ru")
    assert "по-русски" in text
    assert "English" not in text


def test_render_appends_lang_when_missing(tmp_path: Path):
    path = tmp_path / "t.db"
    db.ensure_db(path)
    save("research.user", "Component: {part_number}", path=path)
    text = render("research.user", path=path, part_number="X", output_lang="en")
    assert "Component: X" in text
    assert "English" in text


def test_normalize_output_lang():
    assert normalize_output_lang(None) == DEFAULT_OUTPUT_LANG
    assert normalize_output_lang("EN") == "en"
    assert normalize_output_lang("ru") == "ru"
    assert normalize_output_lang("russian") == "ru"
    assert "English" in output_language_instruction("en")


def test_override_and_reset(tmp_path: Path):
    path = tmp_path / "p.db"
    db.ensure_db(path)
    original = get("research.system", path=path)
    assert original == default_body("research.system")
    save("research.system", "CUSTOM PROMPT", path=path)
    assert get("research.system", path=path) == "CUSTOM PROMPT"
    reset("research.system", path=path)
    assert get("research.system", path=path) == default_body("research.system")


def test_seed_does_not_overwrite(tmp_path: Path):
    path = tmp_path / "s.db"
    db.ensure_db(path)
    save("research.user", "edited", path=path)
    db.seed_prompts(path)
    assert get("research.user", path=path) == "edited"
