"""Quality check API — deterministic gates + persistence."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.schemas.quality import QualityCheckRead, QualityRunRequest
from backend.services import quality as quality_service

router = APIRouter(prefix="/api/quality", tags=["quality"])


@router.post("/drafts/{draft_id}/run", response_model=QualityCheckRead)
async def run_quality(
    draft_id: UUID,
    payload: QualityRunRequest | None = None,
    db: Session = Depends(get_db),
) -> QualityCheckRead:
    req = payload or QualityRunRequest()
    _gate, check, _run_id = await quality_service.run_quality_on_draft(
        db,
        draft_id,
        persist_run=req.persist,
        actor=req.actor,
    )
    return quality_service.to_quality_check_read(check)


@router.get("/checks", response_model=list[QualityCheckRead])
def list_checks(
    content_draft_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[QualityCheckRead]:
    rows = quality_service.list_quality_checks(
        db, content_draft_id=content_draft_id, limit=limit
    )
    return [quality_service.to_quality_check_read(r) for r in rows]
