"""High-level workflow entrypoints."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from backend.orchestrator import nodes
from backend.orchestrator.graph import build_graph
from backend.orchestrator.state import WorkflowState
from backend.schemas.pipeline import PipelineRequest
from backend.services.pipeline import run_research_to_draft


def build_workflow() -> Any:
    """Return a compiled LangGraph workflow (may be None if unavailable)."""
    return build_graph()


async def run_stub_pipeline(topic: str = "ai-automation") -> WorkflowState:
    """
    Run the five-agent pipeline using direct node calls (in-memory).

    Does not publish to X. PublisherAgent refuses unless flags allow and
    the controlled test-publish path is used with an approved draft.
    """
    state: WorkflowState = {"topic": topic, "errors": [], "halted": False}
    state = await nodes.research_node(state)
    state = await nodes.content_node(state)
    state = await nodes.quality_node(state)
    state = await nodes.publish_node(state)
    state = await nodes.monetization_node(state)
    return state


async def run_persisted_research_to_draft(
    session: Session,
    topic: str,
    *,
    force_duplicate: bool = False,
) -> Any:
    """Persist research_items, content_drafts, and agent_runs for the P2 path."""
    return await run_research_to_draft(
        session,
        PipelineRequest(topic=topic, persist=True, force_duplicate=force_duplicate),
    )
