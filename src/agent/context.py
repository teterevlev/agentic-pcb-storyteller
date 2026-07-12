"""Shared prompt context fragments."""

from __future__ import annotations

from typing import Any, Mapping


def format_job_context(
    *,
    project_hint: str = "",
    task_hint: str = "",
    device_hint: str = "",
    object_hint: str = "",
) -> str:
    """Block injected into compare / probe / topology prompts."""
    return (
        "Job context (ground hypotheses and topology in this product when provided; "
        "do not invent an unrelated product story; empty fields mean unknown):\n"
        f"- project: {(project_hint or '').strip() or '—'}\n"
        f"- task: {(task_hint or '').strip() or '—'}\n"
        f"- device: {(device_hint or '').strip() or '—'}\n"
        f"- controlled object: {(object_hint or '').strip() or '—'}"
    )


def job_context_from_state(state: Mapping[str, Any] | None) -> str:
    if not state:
        return format_job_context()
    return format_job_context(
        project_hint=str(state.get("project_hint") or ""),
        task_hint=str(state.get("task_hint") or ""),
        device_hint=str(state.get("device_hint") or ""),
        object_hint=str(state.get("object_hint") or ""),
    )
