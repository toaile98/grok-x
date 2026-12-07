"""Controlled test-publish path — refuses unless safety flags allow."""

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


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def can_attempt_publish(
    draft: ContentDraft,
    settings: Settings,
    *,
    require_approved: bool = True,
) -> tuple[bool, str]:
    """Service-boundary publish gate (blueprint §4 / §9)."""
    if settings.kill_switch:
        return False, "KILL_SWITCH is active — refusing publish"
    if not settings.auto_publish_enabled:
        return False, "AUTO_PUBLISH_ENABLED=false — refusing publish"
    if require_approved and draft.status != "approved":
        return False, f"draft status is '{draft.status}', expected 'approved'"
    if draft.is_duplicate:
        return False, "draft is marked duplicate"
    quality = None  # caller may pass; checked in attempt_test_publish
    _ = quality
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
    allowed, reason = can_attempt_publish(draft, settings)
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

    idempotency_key = f"test-publish:{draft.id}:{uuid4().hex[:8]}"
    queue_item = PublishingQueueItem(
        content_draft_id=draft.id,
        status="publishing",
        scheduled_at=_utcnow(),
        idempotency_key=idempotency_key,
        attempts=1,
    )
    session.add(queue_item)
    session.flush()
    result.queue_item_id = queue_item.id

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
