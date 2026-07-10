"""Load and render editable agent prompts (DB override → defaults)."""

from __future__ import annotations

from pathlib import Path
from string import Formatter

from agent.llm import WRITING_STYLE
from agent.prompts.defaults import PROMPT_DEFAULTS, PROMPT_KEYS

_db_path: Path | None = None


def set_db_path(path: Path | str | None) -> None:
    global _db_path
    _db_path = Path(path) if path else None


def list_prompt_meta() -> list[dict[str, str]]:
    """Ключи с title (из defaults; title в DB может отличаться)."""
    items = []
    for key in PROMPT_KEYS:
        meta = PROMPT_DEFAULTS[key]
        items.append({"key": key, "title": meta["title"]})
    return items


def default_body(key: str) -> str:
    if key not in PROMPT_DEFAULTS:
        raise KeyError(f"unknown prompt key: {key}")
    return PROMPT_DEFAULTS[key]["body"]


def default_title(key: str) -> str:
    if key not in PROMPT_DEFAULTS:
        raise KeyError(f"unknown prompt key: {key}")
    return PROMPT_DEFAULTS[key]["title"]


def get(key: str, *, path: Path | str | None = None) -> str:
    """Тело промпта: из SQLite, иначе default."""
    if key not in PROMPT_DEFAULTS:
        raise KeyError(f"unknown prompt key: {key}")
    try:
        from agent import db

        db_path = path or _db_path
        body = db.get_prompt_body(key, path=db_path)
        if body is not None:
            return body
    except Exception:
        pass
    return PROMPT_DEFAULTS[key]["body"]


def render(key: str, *, path: Path | str | None = None, **kwargs) -> str:
    """Подставить плейсхолдеры. Автоматически добавляет writing_style."""
    template = get(key, path=path)
    params = {"writing_style": WRITING_STYLE, **kwargs}
    # Безопасная подстановка только известных полей шаблона
    names = {
        name
        for _, name, _, _ in Formatter().parse(template)
        if name
    }
    missing = names - set(params)
    if missing:
        # пустые строки для необязательных, чтобы не падать
        for m in missing:
            params.setdefault(m, "")
    return template.format(**{k: params[k] for k in names})


def save(key: str, body: str, *, path: Path | str | None = None) -> None:
    from agent import db

    if key not in PROMPT_DEFAULTS:
        raise KeyError(f"unknown prompt key: {key}")
    db.upsert_prompt(
        key,
        title=PROMPT_DEFAULTS[key]["title"],
        body=body,
        path=path or _db_path,
    )


def reset(key: str, *, path: Path | str | None = None) -> str:
    from agent import db

    if key not in PROMPT_DEFAULTS:
        raise KeyError(f"unknown prompt key: {key}")
    body = PROMPT_DEFAULTS[key]["body"]
    db.upsert_prompt(
        key,
        title=PROMPT_DEFAULTS[key]["title"],
        body=body,
        path=path or _db_path,
    )
    return body
