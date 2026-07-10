"""Generation language helpers (output_lang: en|ru)."""

from __future__ import annotations

from contextvars import ContextVar

DEFAULT_OUTPUT_LANG = "en"

_OUTPUT_LANG: ContextVar[str] = ContextVar("pcb_output_lang", default=DEFAULT_OUTPUT_LANG)

OUTPUT_LANG_INSTRUCTIONS = {
    "en": (
        "Write ALL free-text fields, titles, explanations, hypotheses, "
        "and the final article in English."
    ),
    "ru": (
        "Все свободные текстовые поля, заголовки, объяснения, гипотезы "
        "и финальную статью пиши по-русски."
    ),
}


def normalize_output_lang(lang: str | None) -> str:
    v = (lang or DEFAULT_OUTPUT_LANG).strip().lower()
    if v in ("ru", "rus", "russian"):
        return "ru"
    return "en"


def set_output_lang(lang: str | None) -> str:
    lang = normalize_output_lang(lang)
    _OUTPUT_LANG.set(lang)
    return lang


def get_output_lang() -> str:
    return normalize_output_lang(_OUTPUT_LANG.get())


def output_language_instruction(lang: str | None = None) -> str:
    lang = normalize_output_lang(lang or get_output_lang())
    return OUTPUT_LANG_INSTRUCTIONS[lang]
