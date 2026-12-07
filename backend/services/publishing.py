"""Controlled test-publish + queue job processing — refuses unless safety flags allow."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agents.base import AgentContext, AgentResult
from backend.agents.publisher_agent import PublisherAgent
from backend.config import Settings, get_settings
from backend.integrations.x_client import XClient, XClientError
from backend.models import ContentDraft, PublishedPost, PublishingQueueItem
from backend.schemas.publishing import PublishAttemptResult
from backend.services.agent_runs import persist_agent_invocation
from backend.services.audit import write_audit_log
from backend.services.quality import get_latest_quality_check
from backend.services.queue import already_published_for_draft, build_idempotency_key
from backend.services.safety import is_kill_switch_active, publishing_jobs_allowed


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def can_attempt_publish(
    draft: ContentDraft,
    settings: Settings,
    *,
    require_approved: bool = True,
    session: Session | None = None,
) -> tuple[bool, str]:
    """Service-boundary publish gate (blueprint §4 / §9)."""
    allowed, reason = publishing_jobs_allowed(session, settings)
    if not allowed:
        return False, reason
    if require_approved and draft.status != "approved":
        return False, f"draft status is '{draft.status}', expected 'approved'"
    if draft.is_duplicate:
        return False, "draft is marked duplicate"
    return True, "ok"


async def attempt_test_publish(
    session: Session,
    draft_id: UUID,
    *,
    actor: str = "system",
    dry_run: bool = False,
    settings: Settings | None = None,
    client: XClient | None = None,
    persist_run: bool = True,
) -> PublishAttemptResult:
    """
    Controlled test publish.

    Refuses unless AUTO_PUBLISH_ENABLED and not KILL_SWITCH.
    Without X credentials, refuses safely (no network call).
    Always writes an audit log for the attempt.
    """
    settings = settings or get_settings()
    draft = session.get(ContentDraft, draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="content draft not found")

    client = client or XClient(settings=settings)
    allowed, reason = can_attempt_publish(draft, settings, session=session)
    latest_quality = get_latest_quality_check(session, draft.id)

    result = PublishAttemptResult(
        published=False,
        refused=True,
        reason=reason,
        status="refused",
        dry_run=dry_run,
        auto_publish_enabled=settings.auto_publish_enabled,
        kill_switch=settings.kill_switch,
        credentials_configured=client.is_configured,
        details={
            "draft_status": draft.status,
            "quality_passed": bool(latest_quality.passed) if latest_quality else False,
            "quality_decision": (
                getattr(latest_quality, "decision", None)
                or (latest_quality.checks or {}).get("decision")
                if latest_quality
                else None
            ),
        },
    )

    if not allowed:
        _audit_publish_attempt(session, draft, result, actor=actor)
        _maybe_persist_publisher_run(session, draft, result, persist_run=persist_run)
        return result

    if latest_quality is None or not latest_quality.passed:
        result.reason = "latest quality check missing or not passed"
        result.details["quality_passed"] = False
        _audit_publish_attempt(session, draft, result, actor=actor)
        _maybe_persist_publisher_run(session, draft, result, persist_run=persist_run)
        return result

    if dry_run:
        result.refused = False
        result.status = "dry_run"
        result.reason = "dry_run — no X API call made"
        result.details["would_publish_text_preview"] = draft.body[:80]
        _audit_publish_attempt(session, draft, result, actor=actor)
        _maybe_persist_publisher_run(session, draft, result, persist_run=persist_run)
        return result

    if not client.is_configured:
        result.reason = (
            "X API credentials missing: "
            + ", ".join(client.missing_credentials or ["X_ACCESS_TOKEN"])
        )
        result.status = "credentials_missing"
        _audit_publish_attempt(session, draft, result, actor=actor)
        _maybe_persist_publisher_run(session, draft, result, persist_run=persist_run)
        return result

    scheduled = _utcnow()
    idempotency_key = build_idempotency_key(draft.id, scheduled)
    # Test-publish uses a distinct suffix so it never collides with scheduled jobs.
    idempotency_key = f"test:{idempotency_key}:{uuid4().hex[:8]}"
    queue_item = PublishingQueueItem(
        content_draft_id=draft.id,
        status="publishing",
        scheduled_at=scheduled,
        idempotency_key=idempotency_key,
        attempts=1,
    )
    session.add(queue_item)
    session.flush()
    result.queue_item_id = queue_item.id

    return await _finalize_live_publish(
        session,
        draft=draft,
        queue_item=queue_item,
        result=result,
        client=client,
        actor=actor,
        persist_run=persist_run,
    )


async def process_queue_item(
    session: Session,
    queue_item_id: UUID,
    *,
    actor: str = "worker",
    dry_run: bool = False,
    settings: Settings | None = None,
    client: XClient | None = None,
    persist_run: bool = True,
) -> PublishAttemptResult:
    """
    Process one publishing_queue row.

    Enforces Kill Switch + AUTO_PUBLISH_ENABLED + credentials.
    Idempotent: already-published drafts / items are skipped without a second post.
    Kill Switch leaves the row in the queue (paused) — never deletes it.
    """
    settings = settings or get_settings()
    item = session.get(PublishingQueueItem, queue_item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="publishing queue item not found")

    draft = session.get(ContentDraft, item.content_draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="content draft not found")

    client = client or XClient(settings=settings)
    latest_quality = get_latest_quality_check(session, draft.id)
    result = PublishAttemptResult(
        published=False,
        refused=True,
        reason="",
        status="refused",
        dry_run=dry_run,
        queue_item_id=item.id,
        auto_publish_enabled=settings.auto_publish_enabled,
        kill_switch=is_kill_switch_active(session, settings),
        credentials_configured=client.is_configured,
        details={
            "draft_status": draft.status,
            "queue_status": item.status,
            "idempotency_key": item.idempotency_key,
            "attempts": item.attempts,
            "quality_passed": bool(latest_quality.passed) if latest_quality else False,
        },
    )

    if item.status == "published":
        result.refused = False
        result.status = "already_published"
        result.reason = "queue item already published — idempotent skip"
        existing = already_published_for_draft(session, draft.id)
        if existing:
            result.published = True
            result.x_post_id = existing.x_post_id
            result.published_post_id = existing.id
        _audit_publish_attempt(session, draft, result, actor=actor)
        return result

    existing_post = already_published_for_draft(session, draft.id)
    if existing_post is not None:
        item.status = "published"
        session.add(item)
        session.flush()
        result.published = True
        result.refused = False
        result.status = "already_published"
        result.reason = "draft already has published_posts row — idempotent skip"
        result.x_post_id = existing_post.x_post_id
        result.published_post_id = existing_post.id
        _audit_publish_attempt(session, draft, result, actor=actor)
        return result

    allowed, reason = can_attempt_publish(draft, settings, session=session)
    result.reason = reason
    result.kill_switch = is_kill_switch_active(session, settings)

    if not allowed:
        item.attempts += 1
        # Retain content: pause under kill switch; otherwise leave queued/failed note.
        if is_kill_switch_active(session, settings):
            item.status = "paused"
            item.last_error = reason
        else:
            # AUTO_PUBLISH off — keep queued so enabling later can resume.
            if item.status not in {"paused", "queued", "scheduled"}:
                item.status = "queued"
            item.last_error = reason
        session.add(item)
        session.flush()
        result.details["queue_status"] = item.status
        _audit_publish_attempt(session, draft, result, actor=actor)
        _maybe_persist_publisher_run(session, draft, result, persist_run=persist_run)
        return result

    if latest_quality is None or not latest_quality.passed:
        item.attempts += 1
        item.status = "failed"
        item.last_error = "latest quality check missing or not passed"
        session.add(item)
        session.flush()
        result.reason = item.last_error
        result.status = "refused"
        result.details["quality_passed"] = False
        _audit_publish_attempt(session, draft, result, actor=actor)
        _maybe_persist_publisher_run(session, draft, result, persist_run=persist_run)
        return result

    if dry_run:
        result.refused = False
        result.status = "dry_run"
        result.reason = "dry_run — no X API call made"
        result.details["would_publish_text_preview"] = draft.body[:80]
        _audit_publish_attempt(session, draft, result, actor=actor)
        _maybe_persist_publisher_run(session, draft, result, persist_run=persist_run)
        return result

    if not client.is_configured:
        item.attempts += 1
        item.last_error = (
            "X API credentials missing: "
            + ", ".join(client.missing_credentials or ["X_ACCESS_TOKEN"])
        )
        # Keep in queue for when credentials arrive — do not delete.
        if item.status not in {"queued", "scheduled", "paused"}:
            item.status = "queued"
        session.add(item)
        session.flush()
        result.reason = item.last_error
        result.status = "credentials_missing"
        result.details["queue_status"] = item.status
        _audit_publish_attempt(session, draft, result, actor=actor)
        _maybe_persist_publisher_run(session, draft, result, persist_run=persist_run)
        return result

    item.attempts += 1
    item.status = "publishing"
    session.add(item)
    session.flush()

    return await _finalize_live_publish(
        session,
        draft=draft,
        queue_item=item,
        result=result,
        client=client,
        actor=actor,
        persist_run=persist_run,
    )


async def _finalize_live_publish(
    session: Session,
    *,
    draft: ContentDraft,
    queue_item: PublishingQueueItem,
    result: PublishAttemptResult,
    client: XClient,
    actor: str,
    persist_run: bool,
) -> PublishAttemptResult:
    """Shared Official X API publish finalizer for test-publish and queue jobs."""
    try:
        tweet = await client.create_tweet(draft.body)
    except XClientError as exc:
        queue_item.status = "failed"
        queue_item.last_error = str(exc)
        session.add(queue_item)
        result.reason = str(exc)
        result.status = "api_error"
        result.details["api_error"] = str(exc)
        _audit_publish_attempt(session, draft, result, actor=actor)
        _maybe_persist_publisher_run(session, draft, result, persist_run=persist_run)
        return result

    if not tweet.post_id:
        queue_item.status = "failed"
        queue_item.last_error = "X API returned no post id"
        session.add(queue_item)
        result.reason = "X API returned no post id"
        result.status = "api_error"
        _audit_publish_attempt(session, draft, result, actor=actor)
        _maybe_persist_publisher_run(session, draft, result, persist_run=persist_run)
        return result

    published = PublishedPost(
        content_draft_id=draft.id,
        queue_item_id=queue_item.id,
        x_post_id=tweet.post_id,
        published_at=_utcnow(),
        raw_response=tweet.raw,
    )
    session.add(published)
    queue_item.status = "published"
    queue_item.last_error = None
    draft.status = "published"
    session.add(queue_item)
    session.add(draft)
    session.flush()

    result.published = True
    result.refused = False
    result.status = "published"
    result.reason = "published via Official X API"
    result.x_post_id = tweet.post_id
    result.published_post_id = published.id
    result.queue_item_id = queue_item.id
    _audit_publish_attempt(session, draft, result, actor=actor)
    _maybe_persist_publisher_run(session, draft, result, persist_run=persist_run)
    return result


def _audit_publish_attempt(
    session: Session,
    draft: ContentDraft,
    result: PublishAttemptResult,
    *,
    actor: str,
) -> None:
    write_audit_log(
        session,
        action="publish.attempt",
        actor=actor,
        entity_type="content_draft",
        entity_id=draft.id,
        details={
            "published": result.published,
            "refused": result.refused,
            "status": result.status,
            "reason": result.reason,
            "dry_run": result.dry_run,
            "auto_publish_enabled": result.auto_publish_enabled,
            "kill_switch": result.kill_switch,
            "credentials_configured": result.credentials_configured,
            "x_post_id": result.x_post_id,
            "queue_item_id": str(result.queue_item_id) if result.queue_item_id else None,
        },
    )


def _maybe_persist_publisher_run(
    session: Session,
    draft: ContentDraft,
    result: PublishAttemptResult,
    *,
    persist_run: bool,
) -> None:
    if not persist_run:
        return
    agent_result = AgentResult(
        success=True,
        agent_name="publisher",
        data=result.model_dump(mode="json"),
    )
    persist_agent_invocation(
        session,
        agent_name="publisher",
        input_payload={"content_draft_id": str(draft.id), "dry_run": result.dry_run},
        result=agent_result,
        agent_type="publisher",
    )


async def publisher_agent_decision(
    payload: dict,
    *,
    settings: Settings | None = None,
) -> AgentResult:
    """Used by orchestrator PublisherAgent path without DB side effects."""
    agent = PublisherAgent(settings=settings)
    return await agent.run(AgentContext(payload=payload))


def list_queue_items(session: Session, *, limit: int = 50) -> list[PublishingQueueItem]:
    stmt = (
        select(PublishingQueueItem)
        .order_by(PublishingQueueItem.created_at.desc())
        .limit(limit)
    )
    return list(session.scalars(stmt))
