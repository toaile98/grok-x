"""Controlled publishing, queue, scheduler, kill-switch, and audit APIs."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.schemas.publishing import (
    AuditLogRead,
    EnqueueRequest,
    EnqueueResult,
    KillSwitchRequest,
    ManualPublishRequest,
    ManualPublishResult,
    ProcessQueueRequest,
    PublishAttemptResult,
    QueueItemRead,
    SafetyStatus,
    SchedulerTickRequest,
    SchedulerTickResult,
    TestPublishRequest,
)
from backend.services import publishing as publishing_service
from backend.services import queue as queue_service
from backend.services.audit import list_audit_logs
from backend.services.safety import (
    safety_snapshot,
    set_kill_switch,
)
from backend.services.scheduler import run_scheduler_tick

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


@router.post("/mark-published", response_model=ManualPublishResult)
def mark_published(
    payload: ManualPublishRequest,
    db: Session = Depends(get_db),
) -> ManualPublishResult:
    """
    Đánh dấu đã đăng — local-first manual publish.

    Records published_posts with source=manual and updates draft/queue status.
    Never calls the Official X API and does not require AUTO_PUBLISH_ENABLED.
    """
    return publishing_service.mark_as_published(
        db,
        content_draft_id=payload.content_draft_id,
        queue_item_id=payload.queue_item_id,
        posted_url=payload.posted_url,
        posted_at=payload.posted_at,
        note=payload.note,
        actor=payload.actor,
    )


@router.post("/queue", response_model=EnqueueResult)
def enqueue(
    payload: EnqueueRequest,
    db: Session = Depends(get_db),
) -> EnqueueResult:
    """Enqueue an approved draft. Idempotent on (draft, scheduled minute)."""
    item, created = queue_service.enqueue_draft(
        db,
        payload.content_draft_id,
        scheduled_at=payload.scheduled_at,
        actor=payload.actor,
    )
    return EnqueueResult(created=created, item=QueueItemRead.model_validate(item))


@router.get("/queue", response_model=list[QueueItemRead])
def list_queue(
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[QueueItemRead]:
    rows = queue_service.list_queue_items(db, status=status, limit=limit)
    return [QueueItemRead.model_validate(r) for r in rows]


@router.get("/queue/{item_id}", response_model=QueueItemRead)
def get_queue_item(item_id: UUID, db: Session = Depends(get_db)) -> QueueItemRead:
    item = queue_service.get_queue_item(db, item_id)
    if item is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="publishing queue item not found")
    return QueueItemRead.model_validate(item)


@router.post("/queue/{item_id}/process", response_model=PublishAttemptResult)
async def process_queue_item(
    item_id: UUID,
    payload: ProcessQueueRequest,
    db: Session = Depends(get_db),
) -> PublishAttemptResult:
    """
    Process one queue item inline (worker-equivalent path).

    Enforces Kill Switch / AUTO_PUBLISH_ENABLED / credentials. No live X post
    when flags are off or credentials are missing.
    """
    return await publishing_service.process_queue_item(
        db,
        item_id,
        actor=payload.actor,
        dry_run=payload.dry_run,
    )


@router.post("/scheduler/tick", response_model=SchedulerTickResult)
def scheduler_tick(
    payload: SchedulerTickRequest,
    db: Session = Depends(get_db),
) -> SchedulerTickResult:
    """
    Manual scheduler tick (same gate as Celery beat).

    Default dispatch=false so API calls do not enqueue Celery work in tests.
    """
    result = run_scheduler_tick(
        db,
        actor=payload.actor,
        limit=payload.limit,
        dispatch=payload.dispatch,
    )
    return SchedulerTickResult.model_validate(result)


@router.get("/safety", response_model=SafetyStatus)
def get_safety(db: Session = Depends(get_db)) -> SafetyStatus:
    return SafetyStatus.model_validate(safety_snapshot(db))


@router.post("/kill-switch", response_model=SafetyStatus)
def update_kill_switch(
    payload: KillSwitchRequest,
    db: Session = Depends(get_db),
) -> SafetyStatus:
    """
    Persist Kill Switch. Does not delete queued content.

    When enabling with pause_queued=true, queued/scheduled rows become paused.
    """
    snapshot = set_kill_switch(db, enabled=payload.enabled, actor=payload.actor)
    if payload.enabled and payload.pause_queued:
        queue_service.pause_queued_items_for_kill_switch(db, actor=payload.actor)
    elif not payload.enabled:
        queue_service.resume_paused_items(db, actor=payload.actor)
    return SafetyStatus.model_validate(snapshot)


@router.get("/audit-logs", response_model=list[AuditLogRead])
def get_audit_logs(
    action: str | None = None,
    entity_type: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[AuditLogRead]:
    rows = list_audit_logs(db, action=action, entity_type=entity_type, limit=limit)
    return [AuditLogRead.model_validate(r) for r in rows]
