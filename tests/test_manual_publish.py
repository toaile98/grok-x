"""Manual mark-as-published path — local-first, no X API, AUTO_PUBLISH stays off."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select

from backend.config import get_settings
from backend.integrations.x_client import XClient
from backend.models import AuditLog, ContentDraft, PublishedPost, PublishingQueueItem
from backend.schemas.content import ContentDraftCreate
from backend.services import content as content_service
from backend.services import quality as quality_service
from backend.services.publishing import mark_as_published
from backend.services.queue import enqueue_draft


GOOD_BODY = (
    "Practical AI automation patterns help teams ship safer workflows with clearer ownership."
)


@pytest.fixture()
def draft(db_session):
    row, _ = content_service.create_draft(
        db_session,
        ContentDraftCreate(
            body=GOOD_BODY,
            format="tweet",
            language="en",
            metadata={"sources": [{"url": "https://docs.x.ai/", "title": "xAI"}]},
        ),
    )
    db_session.commit()
    return row


def test_mark_as_published_creates_manual_row_without_x_api(db_session, draft, monkeypatch):
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    monkeypatch.delenv("X_ACCESS_TOKEN", raising=False)
    get_settings.cache_clear()

    calls: list[str] = []

    async def _should_not_run(*_args, **_kwargs):
        calls.append("create_tweet")
        raise AssertionError("X API must not be called for manual publish")

    monkeypatch.setattr(XClient, "create_tweet", _should_not_run)

    posted_at = datetime(2026, 12, 7, 6, 30, tzinfo=timezone.utc)
    result = mark_as_published(
        db_session,
        content_draft_id=draft.id,
        posted_url="https://x.com/someone/status/1234567890123456789",
        posted_at=posted_at,
        note="đăng tay từ dashboard",
        actor="test",
    )
    db_session.commit()

    assert result.published is True
    assert result.already_published is False
    assert result.source == "manual"
    assert result.x_api_called is False
    assert result.auto_publish_enabled is False
    assert result.x_post_id == "1234567890123456789"
    assert result.posted_url.endswith("/status/1234567890123456789")
    assert result.note == "đăng tay từ dashboard"
    assert calls == []

    post = db_session.get(PublishedPost, result.published_post_id)
    assert post is not None
    assert post.source == "manual"
    assert post.posted_url == result.posted_url
    assert post.note == "đăng tay từ dashboard"
    # SQLite may drop tzinfo; compare clock values.
    stored = post.published_at
    if stored.tzinfo is None:
        stored = stored.replace(tzinfo=timezone.utc)
    assert stored == posted_at
    assert post.raw_response.get("source") == "manual"
    assert post.raw_response.get("x_api_called") is False

    refreshed = db_session.get(ContentDraft, draft.id)
    assert refreshed.status == "published"

    audits = list(
        db_session.scalars(select(AuditLog).where(AuditLog.action == "publish.manual"))
    )
    assert len(audits) == 1
    assert audits[0].details["source"] == "manual"
    assert audits[0].details["x_api_called"] is False


def test_mark_as_published_idempotent(db_session, draft):
    first = mark_as_published(db_session, content_draft_id=draft.id, actor="test")
    db_session.commit()
    second = mark_as_published(
        db_session,
        content_draft_id=draft.id,
        posted_url="https://x.com/x/status/999",
        note="should not overwrite",
        actor="test",
    )
    db_session.commit()

    assert first.published is True
    assert second.published is True
    assert second.already_published is True
    assert second.published_post_id == first.published_post_id
    assert second.status == "already_published"

    posts = list(
        db_session.scalars(
            select(PublishedPost).where(PublishedPost.content_draft_id == draft.id)
        )
    )
    assert len(posts) == 1
    assert posts[0].source == "manual"


@pytest.mark.asyncio
async def test_mark_as_published_from_queue_item(db_session, draft):
    await quality_service.run_quality_on_draft(db_session, draft.id)
    item, created = enqueue_draft(db_session, draft.id, actor="test")
    assert created is True
    db_session.commit()

    result = mark_as_published(
        db_session,
        queue_item_id=item.id,
        note="posted outside app",
        actor="test",
    )
    db_session.commit()

    assert result.published is True
    assert result.source == "manual"
    assert result.queue_item_id == item.id
    assert result.x_post_id.startswith("manual:")

    refreshed_item = db_session.get(PublishingQueueItem, item.id)
    assert refreshed_item.status == "published"
    refreshed_draft = db_session.get(ContentDraft, draft.id)
    assert refreshed_draft.status == "published"


def test_mark_published_api_endpoint(client, db_session, draft, monkeypatch):
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    get_settings.cache_clear()

    response = client.post(
        "/api/publishing/mark-published",
        json={
            "content_draft_id": str(draft.id),
            "posted_url": "https://twitter.com/demo/status/9876543210",
            "note": "manual from API",
            "actor": "api-test",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["published"] is True
    assert body["source"] == "manual"
    assert body["x_api_called"] is False
    assert body["auto_publish_enabled"] is False
    assert body["x_post_id"] == "9876543210"

    posts = client.get("/api/analytics/posts?limit=10")
    assert posts.status_code == 200
    rows = posts.json()
    assert any(row["source"] == "manual" and row["x_post_id"] == "9876543210" for row in rows)

    safety = client.get("/api/publishing/safety")
    assert safety.status_code == 200
    assert safety.json()["auto_publish_enabled"] is False


def test_mark_published_requires_target(client):
    response = client.post("/api/publishing/mark-published", json={"actor": "api-test"})
    assert response.status_code == 400


def test_mark_published_missing_draft(client):
    response = client.post(
        "/api/publishing/mark-published",
        json={"content_draft_id": str(uuid4()), "actor": "api-test"},
    )
    assert response.status_code == 404
