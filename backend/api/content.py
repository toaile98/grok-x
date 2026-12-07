"""Content drafts API — versioning + duplicate checks."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.schemas.content import (
    ContentDraftCreate,
    ContentDraftRead,
    ContentDraftVersionCreate,
    DuplicateCheckResult,
)
from backend.services import content as content_service
from backend.services.duplicates import check_duplicate
from backend.services.research import get_research_item

router = APIRouter(prefix="/api/content", tags=["content"])


@router.post("/drafts", response_model=ContentDraftRead)
def create_draft(payload: ContentDraftCreate, db: Session = Depends(get_db)) -> ContentDraftRead:
    if payload.research_item_id is not None:
        item = get_research_item(db, payload.research_item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="research item not found")
    draft, _dup = content_service.create_draft(db, payload)
    return ContentDraftRead.model_validate(draft)


@router.get("/drafts", response_model=list[ContentDraftRead])
def list_drafts(
    content_key: str | None = None,
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[ContentDraftRead]:
    drafts = content_service.list_content_drafts(
        db, content_key=content_key, status=status, limit=limit
    )
    return [ContentDraftRead.model_validate(d) for d in drafts]


@router.get("/drafts/{draft_id}", response_model=ContentDraftRead)
def get_draft(draft_id: UUID, db: Session = Depends(get_db)) -> ContentDraftRead:
    draft = content_service.get_content_draft(db, draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="content draft not found")
    return ContentDraftRead.model_validate(draft)


@router.post("/drafts/{content_key}/versions", response_model=ContentDraftRead)
def create_version(
    content_key: str,
    payload: ContentDraftVersionCreate,
    db: Session = Depends(get_db),
) -> ContentDraftRead:
    draft, _dup = content_service.create_new_version(
        db,
        content_key,
        body=payload.body,
        format=payload.format,
        metadata=payload.metadata,
        force=payload.force,
    )
    return ContentDraftRead.model_validate(draft)


@router.post("/duplicates/check", response_model=DuplicateCheckResult)
def duplicates_check(payload: ContentDraftCreate, db: Session = Depends(get_db)) -> DuplicateCheckResult:
    return check_duplicate(db, payload.body)
