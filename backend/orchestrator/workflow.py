"""High-level workflow entrypoints for Phase 1 scaffold."""

from __future__ import annotations

from typing import Any

from backend.orchestrator import nodes
from backend.orchestrator.graph import build_graph
from backend.orchestrator.state import WorkflowState


def build_workflow() -> Any:
    """Return a compiled LangGraph workflow (may be None if unavailable)."""
    return build_graph()


async def run_stub_pipeline(topic: str = "ai-automation") -> WorkflowState:
    """
    Run the five-agent pipeline using direct node calls.

    Does not publish to X. Quality stub marks drafts as not passed,
    so publish remains blocked even if AUTO_PUBLISH_ENABLED were true.
    """
    state: WorkflowState = {"topic": topic, "errors": [], "halted": False}
    state = await nodes.research_node(state)
    state = await nodes.content_node(state)
    state = await nodes.quality_node(state)
    state = await nodes.publish_node(state)
    state = await nodes.monetization_node(state)
    return state
