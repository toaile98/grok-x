"""Scheduled offline research→draft: gates, wiring, no X publish."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from backend.config import Settings, get_settings
from backend.services import budget as budget_service
from backend.services import draft_scheduler
from backend.services import safety as safety_service
from backend.workers.celery_app import celery_app
from backend.workers.tasks import research_to_draft_tick


def test_beat_schedule_registers_research_to_draft_tick() -> None:
    assert "research-to-draft-tick" in celery_app.conf.beat_schedule
    entry = celery_app.conf.beat_schedule["research-to-draft-tick"]
    assert entry["task"] == "grok_x.research_to_draft_tick"
    assert research_to_draft_tick.name == "grok_x.research_to_draft_tick"
    # Interval is env-driven at import; default clamp is >= 60s.
    assert float(entry["schedule"]) >= 60.0


def test_draft_schedule_interval_env(monkeypatch) -> None:
    monkeypatch.setenv("DRAFT_SCHEDULE_INTERVAL_SECONDS", "1800")
    monkeypatch.setenv("DRAFT_SCHEDULE_ENABLED", "true")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)
    assert settings.draft_schedule_interval_seconds == 1800
    assert settings.draft_schedule_enabled is True
    get_settings.cache_clear()


def test_build_scheduled_topic_uses_catalog_title() -> None:
    settings = Settings(_env_file=None)
    now = datetime(2026, 12, 7, 9, 20, tzinfo=timezone.utc)
    topic = draft_scheduler.build_scheduled_topic(settings, now=now)
    assert topic
    assert "local scheduled draft" not in topic.lower()
    selection = draft_scheduler.pick_scheduled_topic(settings=settings)
    assert selection.language in {"en", "vi"}
    assert selection.topic_id


@pytest.mark.asyncio
async def test_draft_schedule_skips_when_disabled(db_session, monkeypatch) -> None:
    monkeypatch.setenv("DRAFT_SCHEDULE_ENABLED", "false")
    monkeypatch.setenv("KILL_SWITCH", "false")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    result = await draft_scheduler.run_draft_schedule_tick(
        db_session,
        actor="test",
        settings=settings,
    )
    db_session.commit()
    assert result["allowed"] is False
    assert "DRAFT_SCHEDULE_ENABLED" in result["reason"]
    assert result["published"] is False
    assert result["draft_id"] is None
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_draft_schedule_skips_on_kill_switch(db_session, monkeypatch) -> None:
    monkeypatch.setenv("DRAFT_SCHEDULE_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "false")
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    safety_service.set_kill_switch(db_session, enabled=True, actor="test")
    db_session.commit()

    result = await draft_scheduler.run_draft_schedule_tick(
        db_session,
        actor="test",
        settings=settings,
    )
    db_session.commit()
    assert result["allowed"] is False
    assert "KILL_SWITCH" in result["reason"]
    assert result["published"] is False
    assert result["auto_publish_enabled"] is False
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_draft_schedule_skips_when_ai_budget_exceeded(
    db_session, monkeypatch
) -> None:
    monkeypatch.setenv("DRAFT_SCHEDULE_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "false")
    monkeypatch.setenv("DAILY_AI_BUDGET_USD", "1.0")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    budget_service.set_ai_spend_for_tests(db_session, spent_usd=1.0)
    db_session.commit()

    result = await draft_scheduler.run_draft_schedule_tick(
        db_session,
        actor="test",
        settings=settings,
    )
    db_session.commit()
    assert result["allowed"] is False
    assert "budget" in result["reason"].lower()
    assert result["published"] is False
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_draft_schedule_creates_draft_without_publishing(
    db_session, monkeypatch
) -> None:
    monkeypatch.setenv("DRAFT_SCHEDULE_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "false")
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    get_settings.cache_clear()
    settings = Settings(_env_file=None)
    assert settings.auto_publish_enabled is False

    result = await draft_scheduler.run_draft_schedule_tick(
        db_session,
        actor="test",
        topic="scheduled draft unique topic XYZ",
        settings=settings,
    )
    db_session.commit()

    assert result["allowed"] is True
    assert result["published"] is False
    assert result["auto_publish_enabled"] is False
    assert result["halted"] is False
    assert result["draft_id"] is not None
    assert result["research_item_id"] is not None
    get_settings.cache_clear()
