"""Parse multi-job CSV paste for the web console."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass


CSV_HEADER_COLUMNS = [
    "part_numbers",
    "hitl",
    "project",
    "task",
    "device",
    "controlled_object",
]

# Human-readable header for clipboard (matches UI labels).
CSV_HEADER_LABELS = [
    "Part numbers (space separated)",
    "HITL",
    "Project",
    "task",
    "device",
    "controlled object",
]

_HEADER_ALIASES: dict[str, str] = {
    "part_numbers": "part_numbers",
    "part numbers": "part_numbers",
    "part numbers (space separated)": "part_numbers",
    "parts": "part_numbers",
    "hitl": "hitl",
    "project": "project",
    "task": "task",
    "device": "device",
    "controlled_object": "controlled_object",
    "controlled object": "controlled_object",
    "object": "controlled_object",
    "object_hint": "controlled_object",
}


@dataclass
class CsvJobRow:
    part_numbers: list[str]
    hitl: bool
    project: str
    task: str
    device: str
    controlled_object: str
    line_no: int


def delimiter_char(name: str) -> str:
    v = (name or "comma").strip().lower()
    if v in ("semicolon", ";", "semi"):
        return ";"
    if v in ("tab", "\\t", "\t"):
        return "\t"
    return ","


def format_csv_header(delimiter: str = ",") -> str:
    return delimiter.join(CSV_HEADER_LABELS)


def parse_hitl(value: str | None) -> bool:
    """True = HITL on. Empty / 0 / false / no / auto → False."""
    v = (value or "").strip().lower()
    if not v:
        return False
    if v in ("0", "false", "no", "n", "off", "auto", "f"):
        return False
    if v in ("1", "true", "yes", "y", "on", "hitl", "t"):
        return True
    # unknown non-empty → treat as HITL requested
    return True


def parse_part_numbers(value: str) -> list[str]:
    return [p.strip() for p in (value or "").replace(",", " ").split() if p.strip()]


def _normalize_header_cell(cell: str) -> str:
    return " ".join((cell or "").strip().lower().split())


def _map_header(row: list[str]) -> dict[str, int] | None:
    mapping: dict[str, int] = {}
    for i, cell in enumerate(row):
        key = _HEADER_ALIASES.get(_normalize_header_cell(cell))
        if key and key not in mapping:
            mapping[key] = i
    if "part_numbers" not in mapping:
        return None
    return mapping


def _cell(row: list[str], idx: int | None) -> str:
    if idx is None or idx >= len(row):
        return ""
    return (row[idx] or "").strip()


def parse_jobs_csv(
    text: str,
    *,
    delimiter: str = ",",
) -> tuple[list[CsvJobRow], list[str]]:
    """
    Parse CSV text into job rows.
    Returns (rows, errors). Skips blank lines. Header optional if first
    data cell looks like part numbers (contains a letter/digit token).
    """
    errors: list[str] = []
    raw = (text or "").strip()
    if not raw:
        return [], ["CSV is empty"]

    reader = csv.reader(io.StringIO(raw), delimiter=delimiter)
    rows_raw = list(reader)
    if not rows_raw:
        return [], ["CSV is empty"]

    start = 0
    colmap = _map_header(rows_raw[0])
    if colmap is not None:
        start = 1
    else:
        # No header: fixed column order
        colmap = {name: i for i, name in enumerate(CSV_HEADER_COLUMNS)}

    jobs: list[CsvJobRow] = []
    for i, row in enumerate(rows_raw[start:], start=start + 1):
        if not row or all(not (c or "").strip() for c in row):
            continue
        parts = parse_part_numbers(_cell(row, colmap.get("part_numbers")))
        if not parts:
            errors.append(f"Line {i}: missing part numbers")
            continue
        jobs.append(
            CsvJobRow(
                part_numbers=parts,
                hitl=parse_hitl(_cell(row, colmap.get("hitl"))),
                project=_cell(row, colmap.get("project")),
                task=_cell(row, colmap.get("task")),
                device=_cell(row, colmap.get("device")),
                controlled_object=_cell(row, colmap.get("controlled_object")),
                line_no=i,
            )
        )

    if not jobs and not errors:
        errors.append("No job rows found")
    return jobs, errors
