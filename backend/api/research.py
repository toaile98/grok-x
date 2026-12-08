"""Research items API."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.schemas.research import ResearchItemRead, ResearchRunRequest
from backend.services import research as research_service

router = APIRouter(prefix="/api/research", tags=["research"])


@router.post("/run", response_model=ResearchItemRead)
async def run_research(payload: ResearchRunRequest, db: Session = Depends(get_db)) -> ResearchItemRead:
    try:
        _output, _result, _run_id, item = await research_service.run_research(
            db,
            payload.topic,
            language=payload.language,
            persist=payload.persist,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=400, detail="research was not persisted")
    return ResearchItemRead.model_validate(item)


@router.get("/items", response_model=list[ResearchItemRead])
def list_items(
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[ResearchItemRead]:
    items = research_service.list_research_items(db, status=status, limit=limit)
    return [ResearchItemRead.model_validate(i) for i in items]


@router.get("/items/{item_id}", response_model=ResearchItemRead)
def get_item(item_id: UUID, db: Session = Depends(get_db)) -> ResearchItemRead:
    item = research_service.get_research_item(db, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="research item not found")
    return ResearchItemRead.model_validate(item)
