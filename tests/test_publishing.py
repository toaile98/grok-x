"""Publish flag refusals, audit logs, and X client safe failure."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from backend.agents.base import AgentContext
from backend.agents.publisher_agent import PublisherAgent
from backend.config import Settings, get_settings
from backend.integrations.x_client import XClient, XClientError
from backend.models import AuditLog
from backend.schemas.content import ContentDraftCreate
from backend.services import content as content_service
from backend.services import quality as quality_service
from backend.services.publishing import attempt_test_publish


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
    return draft


@pytest.mark.asyncio
async def test_publisher_agent_refuses_when_auto_publish_false() -> None:
    result = await PublisherAgent().run(AgentContext(payload={"status": "approved"}))
    assert result.success
    assert result.data["published"] is False
    assert result.data["refused"] is True
    assert "AUTO_PUBLISH_ENABLED" in result.data["reason"]


@pytest.mark.asyncio
async def test_publisher_agent_refuses_kill_switch(monkeypatch) -> None:
    monkeypatch.setenv("AUTO_PUBLISH_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "true")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)
    result = await PublisherAgent(settings=settings).run(
        AgentContext(payload={"status": "approved"})
    )
    assert result.data["published"] is False
    assert "KILL_SWITCH" in result.data["reason"]
    get_settings.cache_clear()


def test_x_client_fails_safely_without_credentials(monkeypatch) -> None:
    monkeypatch.delenv("X_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("X_CLIENT_ID", raising=False)
    get_settings.cache_clear()
    settings = Settings(_env_file=None)
    client = XClient(settings=settings)
    assert client.is_configured is False
    assert "X_ACCESS_TOKEN" in client.missing_credentials
    with pytest.raises(XClientError, match="credentials not configured"):
        # sync raise path
        client.require_configured()
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_x_client_create_tweet_refuses_without_token(monkeypatch) -> None:
    monkeypatch.delenv("X_ACCESS_TOKEN", raising=False)
    get_settings.cache_clear()
    client = XClient(settings=Settings(_env_file=None))
    with pytest.raises(XClientError, match="X_ACCESS_TOKEN"):
        await client.create_tweet("hello world from grok-x test")
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_test_publish_refuses_default_flags(db_session, approved_draft, monkeypatch):
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    monkeypatch.delenv("KILL_SWITCH", raising=False)
    get_settings.cache_clear()

    await quality_service.run_quality_on_draft(db_session, approved_draft.id)
    result = await attempt_test_publish(db_session, approved_draft.id, actor="test")
    db_session.commit()

    assert result.published is False
    assert result.refused is True
    assert "AUTO_PUBLISH_ENABLED" in result.reason

    audits = list(
        db_session.scalars(select(AuditLog).where(AuditLog.action == "publish.attempt"))
    )
    assert len(audits) == 1
    assert audits[0].details["refused"] is True


@pytest.mark.asyncio
async def test_test_publish_refuses_kill_switch(db_session, approved_draft, monkeypatch):
    monkeypatch.setenv("AUTO_PUBLISH_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "true")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    await quality_service.run_quality_on_draft(db_session, approved_draft.id)
    result = await attempt_test_publish(
        db_session, approved_draft.id, settings=settings, actor="test"
    )
    assert result.published is False
    assert "KILL_SWITCH" in result.reason
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_test_publish_refuses_missing_credentials_when_flags_on(
    db_session, approved_draft, monkeypatch
):
    monkeypatch.setenv("AUTO_PUBLISH_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "false")
    monkeypatch.delenv("X_ACCESS_TOKEN", raising=False)
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    await quality_service.run_quality_on_draft(db_session, approved_draft.id)
    result = await attempt_test_publish(
        db_session, approved_draft.id, settings=settings, actor="test"
    )
    db_session.commit()

    assert result.published is False
    assert result.status == "credentials_missing"
    assert "X_ACCESS_TOKEN" in result.reason
    assert result.credentials_configured is False
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_test_publish_dry_run_when_flags_on(db_session, approved_draft, monkeypatch):
    monkeypatch.setenv("AUTO_PUBLISH_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "false")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    await quality_service.run_quality_on_draft(db_session, approved_draft.id)
    result = await attempt_test_publish(
        db_session,
        approved_draft.id,
        settings=settings,
        dry_run=True,
        actor="test",
    )
    assert result.published is False
    assert result.refused is False
    assert result.status == "dry_run"
    get_settings.cache_clear()


def test_publishing_api_refuses_by_default(client) -> None:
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

    publish = client.post(
        "/api/publishing/test",
        json={"content_draft_id": draft_id, "actor": "api-test"},
    )
    assert publish.status_code == 200
    body = publish.json()
    assert body["published"] is False
    assert body["refused"] is True

    audits = client.get("/api/publishing/audit-logs", params={"action": "publish.attempt"})
    assert audits.status_code == 200
    assert len(audits.json()) >= 1
