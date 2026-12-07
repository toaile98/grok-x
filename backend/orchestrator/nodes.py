"""Orchestrator node helpers wrapping agent stubs."""

from __future__ import annotations

from backend.agents import (
    ContentAgent,
    MonetizationAgent,
    PublisherAgent,
    QualityAgent,
    ResearchAgent,
)
from backend.agents.base import AgentContext
from backend.orchestrator.state import WorkflowState


async def research_node(state: WorkflowState) -> WorkflowState:
    result = await ResearchAgent().run(AgentContext(payload={"topic": state.get("topic", "")}))
    return {**state, "research": result.data}


async def content_node(state: WorkflowState) -> WorkflowState:
    payload = {"topic": state.get("topic", ""), **(state.get("research") or {})}
    result = await ContentAgent().run(AgentContext(payload=payload))
    return {**state, "draft": result.data}


async def quality_node(state: WorkflowState) -> WorkflowState:
    result = await QualityAgent().run(AgentContext(payload=state.get("draft") or {}))
    halted = not bool(result.data.get("passed"))
    return {**state, "quality": result.data, "halted": halted}


async def publish_node(state: WorkflowState) -> WorkflowState:
    if state.get("halted"):
        return {
            **state,
            "publish": {"published": False, "reason": "halted by quality or policy"},
        }
    result = await PublisherAgent().run(AgentContext(payload=state.get("draft") or {}))
    return {**state, "publish": result.data}


async def monetization_node(state: WorkflowState) -> WorkflowState:
    result = await MonetizationAgent().run(AgentContext(payload=state.get("draft") or {}))
    return {**state, "monetization": result.data}
