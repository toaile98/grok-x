"""LangGraph graph definition (skeleton — not wired to live APIs)."""

from __future__ import annotations

from typing import Any

from backend.orchestrator import nodes
from backend.orchestrator.state import WorkflowState


def build_graph() -> Any:
    """
    Build a sequential LangGraph StateGraph when langgraph is available.

    Returns a compiled graph, or None if langgraph cannot be imported
    (tests that only need stubs can use workflow.run_stub_pipeline instead).
    """
    try:
        from langgraph.graph import END, StateGraph
    except ImportError:  # pragma: no cover - dependency present in requirements
        return None

    # Node names must not collide with WorkflowState keys (langgraph constraint).
    graph = StateGraph(WorkflowState)
    graph.add_node("research_step", nodes.research_node)
    graph.add_node("content_step", nodes.content_node)
    graph.add_node("quality_step", nodes.quality_node)
    graph.add_node("publish_step", nodes.publish_node)
    graph.add_node("monetization_step", nodes.monetization_node)

    graph.set_entry_point("research_step")
    graph.add_edge("research_step", "content_step")
    graph.add_edge("content_step", "quality_step")
    graph.add_edge("quality_step", "publish_step")
    graph.add_edge("publish_step", "monetization_step")
    graph.add_edge("monetization_step", END)
    return graph.compile()

