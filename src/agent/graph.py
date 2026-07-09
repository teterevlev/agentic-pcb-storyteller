"""LangGraph wiring for Studio (auto path; HITL via SQLite worker/UI)."""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from agent.article import generate_article, synthesize_article_brief
from agent.compare import compare_profiles
from agent.models import GraphState
from agent.probe import probe_open_questions
from agent.report import build_report
from agent.research import fan_out_research, normalize_part_numbers, research_component
from agent.topology import (
    critique_topology_vs_architecture,
    identify_topology_problems,
    propose_topology_solutions,
    route_after_article_brief,
    route_after_hitl_batch,
    route_after_topology_critique,
)


def _skip_hitl_batch(state: GraphState) -> dict:
    """Studio/auto: без interrupt — помечаем early HITL как применённый."""
    return {"hitl_early_applied": True}


def _skip_hitl_solution(state: GraphState) -> dict:
    return {}


def _build_graph_builder() -> StateGraph:
    return (
        StateGraph(GraphState)
        .add_node("normalize_part_numbers", normalize_part_numbers)
        .add_node("research_component", research_component)
        .add_node("compare_profiles", compare_profiles)
        .add_node("probe_open_questions", probe_open_questions)
        .add_node("synthesize_article_brief", synthesize_article_brief)
        .add_node("identify_topology_problems", identify_topology_problems)
        .add_node("critique_topology_vs_architecture", critique_topology_vs_architecture)
        .add_node("hitl_batch_early_choices", _skip_hitl_batch)
        .add_node("propose_topology_solutions", propose_topology_solutions)
        .add_node("hitl_select_topology_solution", _skip_hitl_solution)
        .add_node("generate_article", generate_article)
        .add_node("build_report", build_report)
        .add_edge(START, "normalize_part_numbers")
        .add_conditional_edges(
            "normalize_part_numbers",
            fan_out_research,
            ["research_component"],
        )
        .add_edge("research_component", "compare_profiles")
        .add_edge("compare_profiles", "probe_open_questions")
        .add_edge("probe_open_questions", "synthesize_article_brief")
        .add_conditional_edges(
            "synthesize_article_brief",
            route_after_article_brief,
            ["identify_topology_problems", "propose_topology_solutions"],
        )
        .add_edge("identify_topology_problems", "critique_topology_vs_architecture")
        .add_conditional_edges(
            "critique_topology_vs_architecture",
            route_after_topology_critique,
            ["identify_topology_problems", "hitl_batch_early_choices"],
        )
        .add_conditional_edges(
            "hitl_batch_early_choices",
            route_after_hitl_batch,
            ["synthesize_article_brief", "propose_topology_solutions"],
        )
        .add_edge("propose_topology_solutions", "hitl_select_topology_solution")
        .add_edge("hitl_select_topology_solution", "generate_article")
        .add_edge("generate_article", "build_report")
        .add_edge("build_report", END)
    )


def build_graph(*, hitl: bool = False, checkpointer=None):
    """Собирает граф для Studio. HITL в проде — через pcb-ui / pcb-worker."""
    kwargs: dict = {"name": "PCB Component Describer"}
    if checkpointer is not None:
        kwargs["checkpointer"] = checkpointer
    return _build_graph_builder().compile(**kwargs)


graph = build_graph()
