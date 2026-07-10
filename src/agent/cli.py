"""Backward compatibility: python -m agent.cli → pcb-ui."""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    """Legacy CLI: no subcommand = submit; otherwise delegates to ui."""
    from agent.ui import main as ui_main

    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help"}:
        return ui_main(args or ["--help"])
    # if already a ui subcommand — pass through
    if args[0] in {"submit", "questions", "answer", "results", "status"}:
        return ui_main(args)
    # legacy: part numbers first → submit
    return ui_main(["submit", *args])


if __name__ == "__main__":
    raise SystemExit(main())
