"""Queue idempotency, scheduler tick, Kill Switch / AUTO_PUBLISH job gates."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from backend.config import Settings, get_settings
from backend.models import AuditLog, PublishingQueueItem
from backend.schemas.content import ContentDraftCreate
from backend.services import content as content_service
from backend.services import quality as quality_service
from backend.services import queue as queue_service
from backend.services.publishing import process_queue_item
from backend.services.safety import is_kill_switch_active, set_kill_switch
from backend.services.scheduler import run_scheduler_tick


GOOD_BODY = (
    "Practical AI automation patterns help teams ship safer workflows with clearer ownership."
)
GOOD_SOURCES = [{"url": "https://docs.x.ai/", "title": "xAI"}]


@pytest.fixture()
def approved_draft(db_session):
    draft, _ = content_service.create_draft(
        db_session,
        ContentDraftCreate(
            body=GOOD_BODY,
            format="tweet",
            language="en",
            metadata={"sources": GOOD_SOURCES},
        ),
    )
    # create_draft leaves status=draft; quality pass + approve for queue.
    draft.status = "approved"
    db_session.add(draft)
    db_session.flush()
    return draft


async def _pass_quality(db_session, draft_id):
    return await quality_service.run_quality_on_draft(db_session, draft_id)


def test_idempotency_key_stable_per_minute():
    from uuid import UUID

    draft_id = UUID("11111111-1111-1111-1111-111111111111")
    t1 = datetime(2026, 12, 7, 10, 15, 22, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 7, 10, 15, 59, tzinfo=timezone.utc)
    t3 = datetime(2026, 12, 7, 10, 16, 0, tzinfo=timezone.utc)
    k1 = queue_service.build_idempotency_key(draft_id, t1)
    k2 = queue_service.build_idempotency_key(draft_id, t2)
    k3 = queue_service.build_idempotency_key(draft_id, t3)
    assert k1 == k2
    assert k1 != k3
    assert k1.startswith("publish:11111111-1111-1111-1111-111111111111:20261207T1015")


@pytest.mark.asyncio
async def test_enqueue_is_idempotent(db_session, approved_draft):
    await _pass_quality(db_session, approved_draft.id)
    scheduled = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
    first, created1 = queue_service.enqueue_draft(
        db_session, approved_draft.id, scheduled_at=scheduled, actor="test"
    )
    second, created2 = queue_service.enqueue_draft(
        db_session, approved_draft.id, scheduled_at=scheduled, actor="test"
    )
    db_session.commit()
    assert created1 is True
    assert created2 is False
    assert first.id == second.id
    assert first.idempotency_key == second.idempotency_key
    rows = list(db_session.scalars(select(PublishingQueueItem)))
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_process_queue_refuses_auto_publish_false(
    db_session, approved_draft, monkeypatch
):
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    monkeypatch.delenv("KILL_SWITCH", raising=False)
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    await _pass_quality(db_session, approved_draft.id)
    item, _ = queue_service.enqueue_draft(db_session, approved_draft.id, actor="test")
    result = await process_queue_item(
        db_session, item.id, settings=settings, actor="test"
    )
    db_session.commit()

    assert result.published is False
    assert result.refused is True
    assert "AUTO_PUBLISH_ENABLED" in result.reason
    db_session.refresh(item)
    assert item.status in {"queued", "paused"}
    assert item.id is not None  # retained
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_process_queue_refuses_kill_switch(
    db_session, approved_draft, monkeypatch
):
    monkeypatch.setenv("AUTO_PUBLISH_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "true")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    await _pass_quality(db_session, approved_draft.id)
    item, _ = queue_service.enqueue_draft(
        db_session, approved_draft.id, actor="test", settings=settings
    )
    assert item.status == "paused"

    result = await process_queue_item(
        db_session, item.id, settings=settings, actor="test"
    )
    db_session.commit()

    assert result.published is False
    assert "KILL_SWITCH" in result.reason
    db_session.refresh(item)
    assert item.status == "paused"
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_process_queue_refuses_missing_credentials(
    db_session, approved_draft, monkeypatch
):
    monkeypatch.setenv("AUTO_PUBLISH_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "false")
    monkeypatch.delenv("X_ACCESS_TOKEN", raising=False)
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    await _pass_quality(db_session, approved_draft.id)
    item, _ = queue_service.enqueue_draft(
        db_session, approved_draft.id, actor="test", settings=settings
    )
    result = await process_queue_item(
        db_session, item.id, settings=settings, actor="test"
    )
    db_session.commit()

    assert result.published is False
    assert result.status == "credentials_missing"
    assert "X_ACCESS_TOKEN" in result.reason
    db_session.refresh(item)
    # Content retained for later when credentials exist.
    assert item.status in {"queued", "scheduled", "paused"}
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_scheduler_tick_skips_when_flags_off(
    db_session, approved_draft, monkeypatch
):
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    monkeypatch.delenv("KILL_SWITCH", raising=False)
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    await _pass_quality(db_session, approved_draft.id)
    past = datetime.now(timezone.utc) - timedelta(minutes=5)
    queue_service.enqueue_draft(
        db_session, approved_draft.id, scheduled_at=past, actor="test"
    )
    tick = run_scheduler_tick(
        db_session,
        settings=settings,
        dispatch=False,
        actor="test",
    )
    db_session.commit()

    assert tick["allowed"] is False
    assert tick["due_count"] >= 1
    assert tick["dispatched"] == []
    assert any("AUTO_PUBLISH" in (s.get("reason") or "") for s in tick["skipped"])

    audits = list(
        db_session.scalars(select(AuditLog).where(AuditLog.action == "scheduler.tick"))
    )
    assert len(audits) >= 1
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_runtime_kill_switch_pauses_queue(
    db_session, approved_draft, monkeypatch
):
    monkeypatch.setenv("AUTO_PUBLISH_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "false")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    await _pass_quality(db_session, approved_draft.id)
    item, _ = queue_service.enqueue_draft(
        db_session, approved_draft.id, actor="test", settings=settings
    )
    assert item.status == "queued"

    set_kill_switch(db_session, enabled=True, actor="test", settings=settings)
    paused = queue_service.pause_queued_items_for_kill_switch(db_session, actor="test")
    db_session.commit()

    assert paused == 1
    assert is_kill_switch_active(db_session, settings) is True
    db_session.refresh(item)
    assert item.status == "paused"

    tick = run_scheduler_tick(
        db_session, settings=settings, dispatch=True, actor="test"
    )
    assert tick["allowed"] is False
    assert "KILL_SWITCH" in tick["reason"]
    assert tick["dispatched"] == []
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_idempotent_skip_when_already_published(
    db_session, approved_draft, monkeypatch
):
    from backend.models import PublishedPost

    monkeypatch.setenv("AUTO_PUBLISH_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "false")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    await _pass_quality(db_session, approved_draft.id)
    item, _ = queue_service.enqueue_draft(
        db_session, approved_draft.id, actor="test", settings=settings
    )
    post = PublishedPost(
        content_draft_id=approved_draft.id,
        queue_item_id=item.id,
        x_post_id="already-1",
        published_at=datetime.now(timezone.utc),
        raw_response={},
    )
    db_session.add(post)
    db_session.flush()

    result = await process_queue_item(
        db_session, item.id, settings=settings, actor="test"
    )
    assert result.status == "already_published"
    assert result.x_post_id == "already-1"
    assert result.published is True
    get_settings.cache_clear()


def test_queue_api_and_safety(client):
    created = client.post(
        "/api/content/drafts",
        json={
            "body": GOOD_BODY,
            "format": "tweet",
            "language": "en",
            "metadata": {"sources": GOOD_SOURCES},
        },
    )
    assert created.status_code == 200
    draft_id = created.json()["id"]

    quality = client.post(f"/api/quality/drafts/{draft_id}/run", json={})
    assert quality.status_code == 200
    assert quality.json()["passed"] is True

    enq = client.post(
        "/api/publishing/queue",
        json={"content_draft_id": draft_id, "actor": "api-test"},
    )
    assert enq.status_code == 200
    body = enq.json()
    assert body["created"] is True
    item_id = body["item"]["id"]

    # Second enqueue same minute → idempotent
    enq2 = client.post(
        "/api/publishing/queue",
        json={"content_draft_id": draft_id, "actor": "api-test"},
    )
    assert enq2.status_code == 200
    assert enq2.json()["created"] is False
    assert enq2.json()["item"]["id"] == item_id

    safety = client.get("/api/publishing/safety")
    assert safety.status_code == 200
    assert safety.json()["auto_publish_enabled"] is False
    assert safety.json()["publishing_jobs_allowed"] is False

    process = client.post(
        f"/api/publishing/queue/{item_id}/process",
        json={"actor": "api-test", "dry_run": False},
    )
    assert process.status_code == 200
    assert process.json()["published"] is False
    assert "AUTO_PUBLISH_ENABLED" in process.json()["reason"]

    kill = client.post(
        "/api/publishing/kill-switch",
        json={"enabled": True, "actor": "api-test", "pause_queued": True},
    )
    assert kill.status_code == 200
    assert kill.json()["kill_switch_active"] is True

    listed = client.get("/api/publishing/queue")
    assert listed.status_code == 200
    assert any(row["id"] == item_id for row in listed.json())

    tick = client.post(
        "/api/publishing/scheduler/tick",
        json={"actor": "api-test", "dispatch": False},
    )
    assert tick.status_code == 200
    assert tick.json()["allowed"] is False
    assert "KILL_SWITCH" in tick.json()["reason"]
