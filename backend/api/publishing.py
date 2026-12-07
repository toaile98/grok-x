"""Controlled publishing + audit log APIs."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.schemas.publishing import AuditLogRead, PublishAttemptResult, TestPublishRequest
from backend.services import publishing as publishing_service
from backend.services.audit import list_audit_logs

router = APIRouter(prefix="/api/publishing", tags=["publishing"])


@router.post("/test", response_model=PublishAttemptResult)
async def test_publish(
    payload: TestPublishRequest,
    db: Session = Depends(get_db),
) -> PublishAttemptResult:
    """
    Controlled test-publish path.

    Refuses unless AUTO_PUBLISH_ENABLED=true and KILL_SWITCH=false.
    Without X credentials, refuses safely and audits the attempt.
    """
    return await publishing_service.attempt_test_publish(
        db,
        payload.content_draft_id,
        actor=payload.actor,
        dry_run=payload.dry_run,
    )


@router.get("/audit-logs", response_model=list[AuditLogRead])
def get_audit_logs(
    action: str | None = None,
    entity_type: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[AuditLogRead]:
    rows = list_audit_logs(db, action=action, entity_type=entity_type, limit=limit)
    return [AuditLogRead.model_validate(r) for r in rows]
