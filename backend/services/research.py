"""Research item persistence and Research Agent orchestration."""

from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agents.base import AgentContext, AgentResult
from backend.agents.research_agent import ResearchAgent
from backend.models import ResearchItem
from backend.schemas.research import ResearchAgentOutput, ResearchItemCreate
from backend.services.agent_runs import persist_agent_invocation


def slugify_topic(topic: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")
    return (slug or "topic")[:96]


def create_research_item(session: Session, payload: ResearchItemCreate) -> ResearchItem:
    item = ResearchItem(
        topic=payload.topic,
        summary=payload.summary,
        sources=payload.sources,
        evidence=payload.evidence,
        status=payload.status,
        agent_run_id=payload.agent_run_id,
    )
    session.add(item)
    session.flush()
    return item


def get_research_item(session: Session, item_id: UUID) -> ResearchItem | None:
    return session.get(ResearchItem, item_id)


def list_research_items(
    session: Session,
    *,
    status: str | None = None,
    limit: int = 50,
) -> list[ResearchItem]:
    stmt = select(ResearchItem).order_by(ResearchItem.created_at.desc()).limit(limit)
    if status:
        stmt = stmt.where(ResearchItem.status == status)
    return list(session.scalars(stmt))


def research_item_from_agent_output(
    output: ResearchAgentOutput,
    *,
    agent_run_id: UUID | None,
) -> ResearchItemCreate:
    status = {
        "create": "approved",
        "reject": "rejected",
        "research_more": "needs_more",
    }.get(output.recommendation, "new")
    evidence: dict[str, Any] = dict(output.evidence)
    evidence.update(
        {
            "content_angle": output.content_angle,
            "audience": output.audience,
            "why_it_matters": output.why_it_matters,
            "verified_facts": output.verified_facts,
            "freshness": output.freshness,
            "commercial_opportunity": output.commercial_opportunity,
            "risk_level": output.risk_level,
            "recommendation": output.recommendation,
        }
    )
    return ResearchItemCreate(
        topic=output.topic,
        summary=output.summary or output.why_it_matters,
        sources=[s.model_dump() for s in output.sources],
        evidence=evidence,
        status=status,
        agent_run_id=agent_run_id,
    )


async def run_research(
    session: Session,
    topic: str,
    *,
    language: str | None = None,
    persist: bool = True,
    agent: ResearchAgent | None = None,
    estimated_cost_usd: float = 0.01,
) -> tuple[ResearchAgentOutput, AgentResult, UUID | None, ResearchItem | None]:
    from backend.services.budget import ai_work_allowed, record_ai_spend

    allowed, budget_reason = ai_work_allowed(session)
    if not allowed:
        raise ValueError(budget_reason)

    agent = agent or ResearchAgent()
    payload: dict[str, Any] = {"topic": topic}
    if language:
        payload["language"] = language
    context = AgentContext(payload=payload)
    result = await agent.run(context)
    if not result.success:
        run = None
        if persist:
            run = persist_agent_invocation(
                session,
                agent_name=agent.name,
                input_payload=payload,
                result=result,
                agent_type=agent.agent_type,
            )
        raise ValueError(result.error or "research agent failed")

    output = ResearchAgentOutput.model_validate(result.data)
    if not output.has_evidence():
        result = AgentResult(
            success=False,
            agent_name=agent.name,
            error="research output missing source URLs",
            data=result.data,
        )
        if persist:
            persist_agent_invocation(
                session,
                agent_name=agent.name,
                input_payload=payload,
                result=result,
                agent_type=agent.agent_type,
            )
        raise ValueError("research output missing source URLs")

    run_id: UUID | None = None
    item: ResearchItem | None = None
    if persist:
        run = persist_agent_invocation(
            session,
            agent_name=agent.name,
            input_payload=payload,
            result=result,
            agent_type=agent.agent_type,
        )
        run_id = run.id
        item = create_research_item(
            session,
            research_item_from_agent_output(output, agent_run_id=run_id),
        )
        # Stub pipeline records a tiny estimated cost so budget gates are exercised.
        record_ai_spend(
            session,
            estimated_cost_usd,
            actor="research",
            reason="research_run",
        )
    return output, result, run_id, item
