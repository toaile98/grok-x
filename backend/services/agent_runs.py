"""Persist agent execution history into agent_runs."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agents.base import AgentResult
from backend.models import AgentRun
from backend.services.agent_registry import ensure_agent


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def start_agent_run(
    session: Session,
    *,
    agent_name: str,
    input_payload: dict[str, Any],
    agent_type: str | None = None,
) -> AgentRun:
    agent = ensure_agent(session, agent_name, agent_type)
    run = AgentRun(
        agent_id=agent.id,
        status="running",
        input_payload=input_payload,
        output_payload={},
        started_at=_utcnow(),
    )
    session.add(run)
    session.flush()
    return run


def finish_agent_run(
    session: Session,
    run: AgentRun,
    result: AgentResult,
) -> AgentRun:
    run.status = "succeeded" if result.success else "failed"
    run.output_payload = {
        "success": result.success,
        "agent_name": result.agent_name or "",
        "data": result.data,
        "error": result.error,
    }
    run.error_message = result.error
    run.finished_at = _utcnow()
    session.add(run)
    session.flush()
    return run


def persist_agent_invocation(
    session: Session,
    *,
    agent_name: str,
    input_payload: dict[str, Any],
    result: AgentResult,
    agent_type: str | None = None,
) -> AgentRun:
    run = start_agent_run(
        session,
        agent_name=agent_name,
        input_payload=input_payload,
        agent_type=agent_type,
    )
    return finish_agent_run(session, run, result)


def get_agent_run(session: Session, run_id: UUID) -> AgentRun | None:
    return session.get(AgentRun, run_id)


def list_agent_runs(
    session: Session,
    *,
    agent_name: str | None = None,
    limit: int = 50,
) -> list[AgentRun]:
    stmt = select(AgentRun).order_by(AgentRun.created_at.desc()).limit(limit)
    if agent_name:
        from backend.models import Agent

        stmt = stmt.join(Agent).where(Agent.name == agent_name)
    return list(session.scalars(stmt))
