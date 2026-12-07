"""Agent registry and run history APIs for the dashboard."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.db import get_db
from backend.models import Agent, AgentRun
from backend.schemas.agents import AgentRead, AgentRunRead
from backend.services.agent_registry import ensure_default_agents
from backend.services.agent_runs import get_agent_run

router = APIRouter(prefix="/api/agents", tags=["agents"])


@router.get("", response_model=list[AgentRead])
def list_agents(
    ensure_defaults: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> list[AgentRead]:
    """List registered agents; optionally seed the five blueprint defaults."""
    if ensure_defaults:
        ensure_default_agents(db)
    rows = list(db.scalars(select(Agent).order_by(Agent.name.asc())))
    return [AgentRead.model_validate(row) for row in rows]


@router.get("/runs", response_model=list[AgentRunRead])
def list_runs(
    agent_name: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[AgentRunRead]:
    stmt = (
        select(AgentRun)
        .options(selectinload(AgentRun.agent))
        .order_by(AgentRun.created_at.desc())
        .limit(limit)
    )
    if agent_name:
        stmt = stmt.join(Agent).where(Agent.name == agent_name)
    rows = list(db.scalars(stmt).unique())
    out: list[AgentRunRead] = []
    for row in rows:
        payload = AgentRunRead.model_validate(row)
        payload.agent_name = row.agent.name if row.agent else None
        out.append(payload)
    return out


@router.get("/runs/{run_id}", response_model=AgentRunRead)
def get_run(run_id: UUID, db: Session = Depends(get_db)) -> AgentRunRead:
    run = get_agent_run(db, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="agent run not found")
    # Ensure relationship for name if possible
    if run.agent_id and run.agent is None:
        run = db.scalars(
            select(AgentRun)
            .options(selectinload(AgentRun.agent))
            .where(AgentRun.id == run_id)
        ).first()
        if run is None:
            raise HTTPException(status_code=404, detail="agent run not found")
    payload = AgentRunRead.model_validate(run)
    payload.agent_name = run.agent.name if run.agent else None
    return payload


@router.get("/{agent_id}", response_model=AgentRead)
def get_agent(agent_id: UUID, db: Session = Depends(get_db)) -> AgentRead:
    agent = db.get(Agent, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="agent not found")
    return AgentRead.model_validate(agent)
