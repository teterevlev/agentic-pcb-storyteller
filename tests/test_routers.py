"""Normalize and topology routers."""

from agent.research import normalize_part_numbers
from agent.topology import route_after_article_brief, route_after_topology_critique


def test_normalize_dedup_upper():
    out = normalize_part_numbers(
        {
            "part_numbers": [" l297 ", "L297", "l298", ""],
            "project_hint": " p ",
            "task_hint": "",
            "device_hint": "",
            "object_hint": "",
        }
    )
    assert out["part_numbers"] == ["L297", "L298"]
    assert out["project_hint"] == "p"


def test_route_after_article_brief():
    assert route_after_article_brief({}) == "identify_topology_problems"
    assert (
        route_after_article_brief({"hitl_early_applied": True})
        == "propose_topology_solutions"
    )


def test_route_after_topology_critique():
    assert (
        route_after_topology_critique({"topology_feedback": ""})
        == "hitl_batch_early_choices"
    )
    assert (
        route_after_topology_critique(
            {"topology_feedback": "regen", "topology_regen_count": 0}
        )
        == "identify_topology_problems"
    )
