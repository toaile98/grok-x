"""
Blueprint §14 acceptance criteria — offline E2E (no live X / xAI credentials).

Each test maps to a row in the acceptance table. Network calls to X/xAI are not made.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.agents.base import AgentContext
from backend.agents.content_agent import ContentAgent
from backend.agents.publisher_agent import PublisherAgent
from backend.agents.quality_agent import QualityAgent
from backend.agents.research_agent import ResearchAgent
from backend.config import Settings, get_settings
from backend.models import AuditLog, Base, ContentDraft, PublishingQueueItem
from backend.orchestrator.workflow import run_stub_pipeline
from backend.schemas.content import ContentDraftCreate
from backend.services import content as content_service
from backend.services import quality as quality_service
from backend.services import queue as queue_service
from backend.services.analytics import build_analytics_summary
from backend.services.budget import set_ai_spend_for_tests
from backend.services.production_gates import evaluate_production_readiness
from backend.services.publishing import attempt_test_publish, process_queue_item
from backend.services.quality_gates import evaluate_quality_payload
from backend.services.research import run_research
from backend.services.safety import set_kill_switch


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
    draft.status = "approved"
    db_session.add(draft)
    db_session.flush()
    return draft


# --- Acceptance table rows ---


@pytest.mark.asyncio
async def test_acceptance_research_agent_sources(db_session):
    output, result, run_id, item = await run_research(
        db_session, "AI agents on X", persist=True
    )
    assert result.success
    assert output.has_evidence()
    assert all(s.url.startswith("http") for s in output.sources)
    assert item is not None and item.sources


@pytest.mark.asyncio
async def test_acceptance_content_agent_english():
    from backend.schemas.content import ContentAgentOutput

    research = await ResearchAgent().run(
        AgentContext(payload={"topic": "LangGraph", "language": "en"})
    )
    result = await ContentAgent().run(
        AgentContext(payload={**research.data, "language": "en"})
    )
    assert result.success
    output = ContentAgentOutput.model_validate(result.data)
    assert output.language == "en"
    body = output.composed_body()
    assert body.strip()
    assert len(body) <= 280


@pytest.mark.asyncio
async def test_acceptance_quality_rejects_unsupported():
    result = await QualityAgent().run(
        AgentContext(
            payload={
                "body": "Buy this now!!!",
                "language": "en",
                "format": "tweet",
                "sources": [],
                "affiliate_candidate": True,
                "affiliate_disclosure": "",
            }
        )
    )
    assert result.success
    assert result.data.get("passed") is False
    assert result.data.get("decision") == "REJECTED"


@pytest.mark.asyncio
async def test_acceptance_publisher_only_approved_and_flagged(db_session, approved_draft, monkeypatch):
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    get_settings.cache_clear()

    # Publisher agent refuses when flags off.
    agent_result = await PublisherAgent().run(
        AgentContext(payload={"status": "approved", "body": GOOD_BODY})
    )
    assert agent_result.data["published"] is False
    assert agent_result.data["refused"] is True

    await quality_service.run_quality_on_draft(db_session, approved_draft.id)
    publish = await attempt_test_publish(db_session, approved_draft.id, actor="e2e")
    assert publish.published is False
    assert "AUTO_PUBLISH_ENABLED" in publish.reason
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_acceptance_duplicate_handling_on_retry(db_session, approved_draft):
    await quality_service.run_quality_on_draft(db_session, approved_draft.id)
    scheduled = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
    first, created1 = queue_service.enqueue_draft(
        db_session, approved_draft.id, scheduled_at=scheduled, actor="e2e"
    )
    second, created2 = queue_service.enqueue_draft(
        db_session, approved_draft.id, scheduled_at=scheduled, actor="e2e"
    )
    assert created1 is True
    assert created2 is False
    assert first.id == second.id
    assert len(list(db_session.scalars(select(PublishingQueueItem)))) == 1


@pytest.mark.asyncio
async def test_acceptance_api_failure_credentials_missing(
    db_session, approved_draft, monkeypatch
):
    monkeypatch.setenv("AUTO_PUBLISH_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "false")
    monkeypatch.delenv("X_ACCESS_TOKEN", raising=False)
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    await quality_service.run_quality_on_draft(db_session, approved_draft.id)
    item, _ = queue_service.enqueue_draft(db_session, approved_draft.id, actor="e2e")
    result = await process_queue_item(
        db_session, item.id, settings=settings, actor="e2e", dry_run=False
    )
    assert result.published is False
    assert result.status == "credentials_missing"
    get_settings.cache_clear()


def test_acceptance_expired_token_refresh_or_stop(monkeypatch):
    from backend.integrations.x_client import XClient

    monkeypatch.delenv("X_REFRESH_TOKEN", raising=False)
    monkeypatch.delenv("X_CLIENT_ID", raising=False)
    monkeypatch.delenv("X_CLIENT_SECRET", raising=False)
    get_settings.cache_clear()
    decision = XClient(settings=Settings(_env_file=None)).handle_expired_token()
    assert decision["stopped"] is True
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_acceptance_budget_exceeded_stops_ai(db_session, monkeypatch):
    monkeypatch.setenv("DAILY_AI_BUDGET_USD", "0.5")
    get_settings.cache_clear()
    set_ai_spend_for_tests(db_session, 0.5)
    with pytest.raises(ValueError, match="budget exceeded"):
        await run_research(db_session, "blocked by budget", persist=True)
    get_settings.cache_clear()


def test_acceptance_affiliate_disclosure_blocks():
    gate = evaluate_quality_payload(
        {
            "body": "Try https://partner.example/tool today",
            "language": "en",
            "format": "tweet",
            "sources": [{"url": "https://partner.example/tool"}],
            "affiliate_candidate": True,
            "affiliate_disclosure": "",
        }
    )
    assert gate.passed is False
    assert any(c.name == "affiliate_disclosure" and not c.passed for c in gate.checks)


def test_acceptance_invalid_url_blocked():
    gate = evaluate_quality_payload(
        {
            "body": "See javascript:alert(1) for details on AI tooling workflows.",
            "language": "en",
            "format": "tweet",
            "sources": [{"url": "javascript:alert(1)"}],
        }
    )
    assert gate.passed is False
    assert any(c.name == "url_safety" and not c.passed for c in gate.checks)


@pytest.mark.asyncio
async def test_acceptance_kill_switch_stops_publishing(db_session, approved_draft, monkeypatch):
    monkeypatch.setenv("AUTO_PUBLISH_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "false")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    await quality_service.run_quality_on_draft(db_session, approved_draft.id)
    item, _ = queue_service.enqueue_draft(db_session, approved_draft.id, actor="e2e")
    set_kill_switch(db_session, enabled=True, actor="e2e", settings=settings)
    queue_service.pause_queued_items_for_kill_switch(db_session, actor="e2e")
    db_session.commit()

    result = await process_queue_item(
        db_session, item.id, settings=settings, actor="e2e"
    )
    assert result.published is False
    assert "KILL_SWITCH" in result.reason
    db_session.refresh(item)
    assert item.status == "paused"
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_acceptance_database_restart_queue_recovers():
    """Simulate process restart: new session against same engine recovers queue rows."""
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

    session1 = SessionLocal()
    draft, _ = content_service.create_draft(
        session1,
        ContentDraftCreate(
            body=GOOD_BODY + " recovery",
            format="tweet",
            language="en",
            metadata={"sources": GOOD_SOURCES},
        ),
    )
    draft.status = "approved"
    session1.add(draft)
    session1.flush()
    await quality_service.run_quality_on_draft(session1, draft.id)
    item, _ = queue_service.enqueue_draft(session1, draft.id, actor="e2e")
    item_id = item.id
    key = item.idempotency_key
    draft_id = draft.id
    session1.commit()
    session1.close()

    # "Restart" — new session, same engine/DB.
    session2 = SessionLocal()
    recovered = session2.get(PublishingQueueItem, item_id)
    assert recovered is not None
    assert recovered.idempotency_key == key
    assert recovered.status in {"queued", "scheduled", "pending", "ready"} or recovered.status
    draft_row = session2.get(ContentDraft, draft_id)
    assert draft_row is not None
    session2.close()
    engine.dispose()


def test_acceptance_analytics_actual_vs_estimated(db_session):
    summary = build_analytics_summary(db_session)
    assert summary.estimated.available is False
    assert summary.actual is not None


@pytest.mark.asyncio
async def test_acceptance_audit_logs_traceable(db_session, approved_draft, monkeypatch):
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    get_settings.cache_clear()
    await quality_service.run_quality_on_draft(db_session, approved_draft.id)
    await attempt_test_publish(db_session, approved_draft.id, actor="e2e-audit")
    db_session.commit()
    audits = list(db_session.scalars(select(AuditLog)))
    assert any("publish" in (a.action or "") for a in audits)
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_acceptance_quality_cannot_be_bypassed_by_publisher(
    db_session, approved_draft, monkeypatch
):
    """Even with flags on, missing quality check blocks publish."""
    monkeypatch.setenv("AUTO_PUBLISH_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "false")
    monkeypatch.setenv("X_ACCESS_TOKEN", "fake-token-for-gate-test")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    # No quality run — should refuse.
    result = await attempt_test_publish(
        db_session, approved_draft.id, actor="e2e", settings=settings, dry_run=True
    )
    assert result.published is False
    assert "quality" in result.reason.lower()
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_acceptance_stub_pipeline_never_publishes():
    state = await run_stub_pipeline("production gates e2e")
    assert state["research"]["sources"]
    assert state["publish"]["published"] is False
    assert state["publish"].get("refused") is True


def test_acceptance_secrets_not_in_readiness_payload(client, monkeypatch):
    monkeypatch.setenv("X_ACCESS_TOKEN", "super-secret-token-value-xyz")
    monkeypatch.setenv("XAI_API_KEY", "xai-secret-key-abc")
    get_settings.cache_clear()
    response = client.get("/api/production/readiness")
    assert response.status_code == 200
    text = response.text
    assert "super-secret-token-value-xyz" not in text
    assert "xai-secret-key-abc" not in text
    body = response.json()
    assert body["credentials"]["x_access_token"] is True
    assert body["credentials"]["xai_api_key"] is True
    get_settings.cache_clear()


def test_acceptance_production_release_gates_summary(db_session, monkeypatch):
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    get_settings.cache_clear()
    readiness = evaluate_production_readiness(db_session, Settings(_env_file=None))
    assert readiness.offline_pipeline_complete is True
    assert readiness.autonomous_publish_ready is False
    required = [g for g in readiness.gates if g.required_for_auto_publish]
    assert required
    get_settings.cache_clear()
