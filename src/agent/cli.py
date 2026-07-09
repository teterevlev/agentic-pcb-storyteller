"""Консольный запуск пайплайна: авто или HITL."""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path
from typing import Any

from langgraph.types import Command

from agent.graph import build_graph


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=(
            "Анализ BOM → статья. По умолчанию авто-выбор вариантов; "
            "с --hitl человек выбирает primary (номер или свой текст)."
        )
    )
    p.add_argument(
        "part_numbers",
        nargs="+",
        help="Part numbers компонентов",
    )
    p.add_argument(
        "--hitl",
        action="store_true",
        help="Human-in-the-loop: выбор primary на ключевых шагах",
    )
    p.add_argument("--project", default="", help="project_hint для §1")
    p.add_argument("--task", default="", help="task_hint для §1")
    p.add_argument("--device", default="", help="device_hint для §1")
    p.add_argument("--object", dest="object_hint", default="", help="object_hint для §1")
    p.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Файл для report (по умолчанию — stdout)",
    )
    p.add_argument(
        "--article-only",
        action="store_true",
        help="Печатать только статью (full_text), не весь report",
    )
    return p.parse_args(argv)


def _print_single_question(q: dict[str, Any], *, index: int | None = None) -> None:
    title = q.get("title") or q.get("kind") or "Выбор"
    if index is not None:
        title = f"{title}" if title[0].isdigit() else f"{index}. {title}"
    prompt = q.get("prompt") or ""
    options = list(q.get("options") or [])
    print()
    print("-" * 72)
    print(title)
    print("-" * 72)
    if prompt:
        print(prompt)
        print()
    for i, opt in enumerate(options, 1):
        print(f"  [{i}] {opt}")
    print()
    print(f"Введите номер варианта (1–{len(options)}) или свой текст.")


def _print_interrupt(payload: dict[str, Any]) -> None:
    if payload.get("kind") == "batch_early" and payload.get("questions"):
        title = payload.get("title") or "Выбор вариантов"
        prompt = payload.get("prompt") or ""
        print()
        print("=" * 72)
        print(title)
        print("=" * 72)
        if prompt:
            print(prompt)
        return
    title = payload.get("title") or payload.get("kind") or "Выбор"
    prompt = payload.get("prompt") or ""
    options = list(payload.get("options") or [])
    print()
    print("=" * 72)
    print(title)
    print("=" * 72)
    if prompt:
        print(prompt)
        print()
    for i, opt in enumerate(options, 1):
        print(f"  [{i}] {opt}")
    print()
    print(f"Введите номер варианта (1–{len(options)}) или свой текст.")


def _read_choice(options: list[str]) -> dict[str, Any]:
    while True:
        try:
            raw = input("> ").strip()
        except EOFError:
            print("\nПрервано.", file=sys.stderr)
            sys.exit(1)
        if not raw:
            print("Пустой ввод. Номер или текст:")
            continue
        if raw.isdigit():
            idx = int(raw)
            if 1 <= idx <= len(options):
                return {"mode": "index", "index": idx - 1}
            print(f"Номер вне диапазона 1–{len(options)}.")
            continue
        return {"mode": "custom", "text": raw}


def _read_batch_answers(questions: list[dict[str, Any]]) -> dict[str, Any]:
    answers: dict[str, Any] = {}
    for i, q in enumerate(questions, 1):
        _print_single_question(q, index=i)
        answers[str(q["id"])] = _read_choice(list(q.get("options") or []))
        print(f"Принято [{q['id']}]: {answers[str(q['id'])]}")
    return {"answers": answers}


def _extract_interrupts(result: Any) -> list[Any]:
    if isinstance(result, dict) and "__interrupt__" in result:
        return list(result["__interrupt__"] or [])
    return []


def _run_auto(args: argparse.Namespace) -> dict:
    g = build_graph(hitl=False)
    return g.invoke(
        {
            "part_numbers": args.part_numbers,
            "project_hint": args.project,
            "task_hint": args.task,
            "device_hint": args.device,
            "object_hint": args.object_hint,
            "hitl": False,
        }
    )


def _run_hitl(args: argparse.Namespace) -> dict:
    g = build_graph(hitl=True)
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    print(
        "Сбор кандидатов (вопросы 1–3 зададим одним блоком после анализа)…",
        file=sys.stderr,
    )
    result = g.invoke(
        {
            "part_numbers": args.part_numbers,
            "project_hint": args.project,
            "task_hint": args.task,
            "device_hint": args.device,
            "object_hint": args.object_hint,
            "hitl": True,
        },
        config,
    )

    while True:
        interrupts = _extract_interrupts(result)
        if not interrupts:
            break
        payload = interrupts[0].value
        if not isinstance(payload, dict):
            payload = {"title": "Выбор", "prompt": str(payload), "options": []}

        if payload.get("kind") == "batch_early":
            questions = list(payload.get("questions") or [])
            _print_interrupt(payload)
            choice = _read_batch_answers(questions)
        else:
            options = list(payload.get("options") or [])
            _print_interrupt(payload)
            choice = _read_choice(options)
            print(f"Принято: {choice}")

        print("Продолжаю…", file=sys.stderr)
        result = g.invoke(Command(resume=choice), config)

    return result


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    print(
        f"Запуск ({'HITL' if args.hitl else 'auto'}): "
        + ", ".join(args.part_numbers),
        file=sys.stderr,
    )
    result = _run_hitl(args) if args.hitl else _run_auto(args)

    if args.article_only:
        article = result.get("article")
        text = article.full_text if article is not None else ""
    else:
        text = result.get("report") or ""

    if args.output is not None:
        args.output.write_text(text, encoding="utf-8")
        print(f"Записано: {args.output}", file=sys.stderr)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
