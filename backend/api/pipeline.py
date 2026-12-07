"""Research → draft pipeline API (publish remains disabled)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.schemas.agents import AgentRunRead
from backend.schemas.pipeline import PipelineRequest, PipelineResult
from backend.services.agent_runs import list_agent_runs
from backend.services.pipeline import run_research_to_draft

router = APIRouter(prefix="/api", tags=["pipeline"])


@router.post("/pipeline/research-to-draft", response_model=PipelineResult)
async def research_to_draft(
    payload: PipelineRequest,
    db: Session = Depends(get_db),
) -> PipelineResult:
    return await run_research_to_draft(db, payload)


@router.get("/agent-runs", response_model=list[AgentRunRead])
def agent_runs(
    agent_name: str | None = None,
    limit: int = 50,
    db: Session = Depends(get_db),
) -> list[AgentRunRead]:
    runs = list_agent_runs(db, agent_name=agent_name, limit=limit)
    return [AgentRunRead.model_validate(r) for r in runs]
