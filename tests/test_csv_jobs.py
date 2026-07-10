"""CSV multi-job paste parsing."""

from agent.web.csv_jobs import (
    format_csv_header,
    parse_hitl,
    parse_jobs_csv,
    parse_part_numbers,
)


def test_parse_hitl():
    assert parse_hitl("") is False
    assert parse_hitl("0") is False
    assert parse_hitl("false") is False
    assert parse_hitl("no") is False
    assert parse_hitl("auto") is False
    assert parse_hitl("1") is True
    assert parse_hitl("yes") is True
    assert parse_hitl("HITL") is True


def test_parse_part_numbers():
    assert parse_part_numbers("L297 L298,ISO1450") == ["L297", "L298", "ISO1450"]


def test_parse_csv_with_header():
    text = (
        "Part numbers (space separated),HITL,Project,task,device,controlled object\n"
        "L297 L298,0,Robot,Positioning,Drive module,Wheel\n"
        "STM32F303 ISO1450,yes,Gate,Sense,Board,Valve\n"
    )
    rows, errors = parse_jobs_csv(text, delimiter=",")
    assert errors == []
    assert len(rows) == 2
    assert rows[0].part_numbers == ["L297", "L298"]
    assert rows[0].hitl is False
    assert rows[0].project == "Robot"
    assert rows[0].controlled_object == "Wheel"
    assert rows[1].hitl is True
    assert rows[1].part_numbers == ["STM32F303", "ISO1450"]


def test_parse_csv_semicolon_no_header():
    text = "A B;1;P;T;D;O\nC;false;P2;T2;D2;O2\n"
    rows, errors = parse_jobs_csv(text, delimiter=";")
    assert errors == []
    assert len(rows) == 2
    assert rows[0].hitl is True
    assert rows[1].hitl is False
    assert rows[1].project == "P2"


def test_parse_csv_skips_bad_rows():
    text = "part_numbers,hitl,project,task,device,controlled_object\n,0,P,T,D,O\nX Y,0,P,T,D,O\n"
    rows, errors = parse_jobs_csv(text)
    assert len(rows) == 1
    assert rows[0].part_numbers == ["X", "Y"]
    assert any("missing part numbers" in e for e in errors)


def test_format_csv_header():
    h = format_csv_header(",")
    assert "Part numbers (space separated)" in h
    assert "controlled object" in h
    assert h.count(",") == 5
