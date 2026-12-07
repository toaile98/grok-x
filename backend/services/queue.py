"""Publishing queue: enqueue, due selection, idempotent keys, safe retries."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.config import Settings, get_settings
from backend.models import ContentDraft, PublishedPost, PublishingQueueItem
from backend.services.audit import write_audit_log
from backend.services.quality import get_latest_quality_check
from backend.services.safety import is_kill_switch_active, publishing_jobs_allowed


# Terminal / in-flight statuses that block a new enqueue for the same key.
ACTIVE_QUEUE_STATUSES = frozenset(
    {"queued", "scheduled", "publishing", "published", "paused"}
)
PROCESSABLE_STATUSES = frozenset({"queued", "scheduled", "paused", "failed"})


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_scheduled_at(scheduled_at: datetime | None = None) -> datetime:
    """Store schedule instants in UTC, floored to the minute for stable keys."""
    ts = scheduled_at or _utcnow()
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    else:
        ts = ts.astimezone(timezone.utc)
    return ts.replace(second=0, microsecond=0)


def build_idempotency_key(content_draft_id: UUID, scheduled_at: datetime) -> str:
    """Stable key so retries cannot create duplicate posts for the same slot."""
    ts = normalize_scheduled_at(scheduled_at)
    return f"publish:{content_draft_id}:{ts.strftime('%Y%m%dT%H%M')}"


def get_queue_item(session: Session, item_id: UUID) -> PublishingQueueItem | None:
    return session.get(PublishingQueueItem, item_id)


def get_by_idempotency_key(
    session: Session, idempotency_key: str
) -> PublishingQueueItem | None:
    return session.scalar(
        select(PublishingQueueItem).where(
            PublishingQueueItem.idempotency_key == idempotency_key
        )
    )


def list_queue_items(
    session: Session,
    *,
    status: str | None = None,
    limit: int = 50,
) -> list[PublishingQueueItem]:
    stmt = select(PublishingQueueItem).order_by(
        PublishingQueueItem.scheduled_at.asc(),
        PublishingQueueItem.created_at.desc(),
    )
    if status:
        stmt = stmt.where(PublishingQueueItem.status == status)
    stmt = stmt.limit(limit)
    return list(session.scalars(stmt))


def list_due_queue_items(
    session: Session,
    *,
    now: datetime | None = None,
    limit: int = 20,
) -> list[PublishingQueueItem]:
    """Items ready for the scheduler tick (due + processable)."""
    now = now or _utcnow()
    stmt = (
        select(PublishingQueueItem)
        .where(PublishingQueueItem.status.in_(tuple(PROCESSABLE_STATUSES)))
        .where(
            (PublishingQueueItem.scheduled_at.is_(None))
            | (PublishingQueueItem.scheduled_at <= now)
        )
        .order_by(PublishingQueueItem.scheduled_at.asc())
        .limit(limit)
    )
    return list(session.scalars(stmt))


def enqueue_draft(
    session: Session,
    content_draft_id: UUID,
    *,
    scheduled_at: datetime | None = None,
    actor: str = "system",
    settings: Settings | None = None,
) -> tuple[PublishingQueueItem, bool]:
    """
    Enqueue an approved draft for scheduled publishing.

    Returns (item, created). Reuses existing row for the same idempotency key.
    Does not publish. Kill Switch does not delete existing queue rows.
    """
    settings = settings or get_settings()
    draft = session.get(ContentDraft, content_draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="content draft not found")
    if draft.status != "approved":
        raise HTTPException(
            status_code=400,
            detail=f"only approved drafts may be queued (status={draft.status})",
        )
    if draft.is_duplicate:
        raise HTTPException(status_code=400, detail="draft is marked duplicate")

    latest_quality = get_latest_quality_check(session, draft.id)
    if latest_quality is None or not latest_quality.passed:
        raise HTTPException(
            status_code=400,
            detail="latest quality check missing or not passed",
        )

    scheduled = normalize_scheduled_at(scheduled_at)
    key = build_idempotency_key(draft.id, scheduled)
    existing = get_by_idempotency_key(session, key)
    if existing is not None:
        write_audit_log(
            session,
            action="queue.enqueue",
            actor=actor,
            entity_type="publishing_queue",
            entity_id=existing.id,
            details={
                "created": False,
                "idempotency_key": key,
                "status": existing.status,
                "content_draft_id": str(draft.id),
            },
        )
        return existing, False

    # Kill switch / auto-publish do not block enqueue — only dispatch.
    # When kill switch is on, mark as paused so visibility is clear.
    initial_status = "paused" if is_kill_switch_active(session, settings) else "queued"

    item = PublishingQueueItem(
        content_draft_id=draft.id,
        status=initial_status,
        scheduled_at=scheduled,
        idempotency_key=key,
        attempts=0,
    )
    session.add(item)
    try:
        with session.begin_nested():
            session.flush()
    except IntegrityError:
        # Concurrent enqueue with same key — return the winner.
        raced = get_by_idempotency_key(session, key)
        if raced is None:
            raise
        write_audit_log(
            session,
            action="queue.enqueue",
            actor=actor,
            entity_type="publishing_queue",
            entity_id=raced.id,
            details={
                "created": False,
                "idempotency_key": key,
                "status": raced.status,
                "content_draft_id": str(draft.id),
                "race": True,
            },
        )
        return raced, False

    write_audit_log(
        session,
        action="queue.enqueue",
        actor=actor,
        entity_type="publishing_queue",
        entity_id=item.id,
        details={
            "created": True,
            "idempotency_key": key,
            "status": item.status,
            "scheduled_at": scheduled.isoformat(),
            "content_draft_id": str(draft.id),
            "kill_switch_active": is_kill_switch_active(session, settings),
        },
    )
    return item, True


def pause_queued_items_for_kill_switch(
    session: Session,
    *,
    actor: str = "system",
) -> int:
    """
    Mark queued/scheduled items as paused when Kill Switch engages.

    Does not delete rows. Returns number of rows updated.
    """
    items = list(
        session.scalars(
            select(PublishingQueueItem).where(
                PublishingQueueItem.status.in_(("queued", "scheduled"))
            )
        )
    )
    for item in items:
        item.status = "paused"
        item.last_error = "KILL_SWITCH active — job paused (content retained)"
        session.add(item)
    if items:
        session.flush()
        write_audit_log(
            session,
            action="queue.pause_for_kill_switch",
            actor=actor,
            entity_type="publishing_queue",
            entity_id=None,
            details={"paused_count": len(items)},
        )
    return len(items)


def resume_paused_items(
    session: Session,
    *,
    actor: str = "system",
    settings: Settings | None = None,
) -> int:
    """Move paused items back to queued when Kill Switch is cleared."""
    settings = settings or get_settings()
    if is_kill_switch_active(session, settings):
        return 0
    items = list(
        session.scalars(
            select(PublishingQueueItem).where(PublishingQueueItem.status == "paused")
        )
    )
    for item in items:
        item.status = "queued"
        if item.last_error and "KILL_SWITCH" in item.last_error:
            item.last_error = None
        session.add(item)
    if items:
        session.flush()
        write_audit_log(
            session,
            action="queue.resume_after_kill_switch",
            actor=actor,
            entity_type="publishing_queue",
            entity_id=None,
            details={"resumed_count": len(items)},
        )
    return len(items)


def already_published_for_draft(
    session: Session, content_draft_id: UUID
) -> PublishedPost | None:
    return session.scalar(
        select(PublishedPost)
        .where(PublishedPost.content_draft_id == content_draft_id)
        .order_by(PublishedPost.published_at.desc())
        .limit(1)
    )


def scheduler_tick_gate(
    session: Session,
    settings: Settings | None = None,
) -> tuple[bool, str]:
    """Gate for the periodic scheduler — same flags as publish jobs."""
    return publishing_jobs_allowed(session, settings)
