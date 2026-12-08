"""Orchestrator node helpers wrapping agents."""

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
    payload = {"topic": state.get("topic", "")}
    if state.get("language"):
        payload["language"] = state.get("language")
    result = await ResearchAgent().run(AgentContext(payload=payload))
    errors = list(state.get("errors") or [])
    if not result.success:
        errors.append(result.error or "research failed")
    return {**state, "research": result.data, "errors": errors}


async def content_node(state: WorkflowState) -> WorkflowState:
    research = state.get("research") or {}
    payload = {"topic": state.get("topic", ""), **research}
    evidence = research.get("evidence") if isinstance(research, dict) else {}
    language = state.get("language") or (
        evidence.get("language") if isinstance(evidence, dict) else None
    )
    if language:
        payload["language"] = language
    result = await ContentAgent().run(AgentContext(payload=payload))
    errors = list(state.get("errors") or [])
    if not result.success:
        errors.append(result.error or "content failed")
    return {**state, "draft": result.data, "errors": errors}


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
