"""Celery worker task wiring — eager mode, no live X."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.config import Settings, get_settings
from backend.schemas.content import ContentDraftCreate
from backend.services import content as content_service
from backend.services import quality as quality_service
from backend.services import queue as queue_service
from backend.workers.celery_app import celery_app, heartbeat
from backend.workers.tasks import (
    process_publish_queue_item,
    research_to_draft_tick,
    scheduler_tick,
)


GOOD_BODY = (
    "Practical AI automation patterns help teams ship safer workflows with clearer ownership."
)
GOOD_SOURCES = [{"url": "https://docs.x.ai/", "title": "xAI"}]


@pytest.fixture()
def eager_celery(monkeypatch):
    monkeypatch.setenv("AUTO_PUBLISH_ENABLED", "false")
    monkeypatch.setenv("KILL_SWITCH", "false")
    get_settings.cache_clear()
    previous = celery_app.conf.task_always_eager
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True
    yield
    celery_app.conf.task_always_eager = previous
    get_settings.cache_clear()


def test_heartbeat_task(eager_celery):
    result = heartbeat.delay().get()
    assert result["status"] == "ok"


@pytest.mark.asyncio
async def test_scheduler_tick_task_refuses_dispatch(
    db_session, eager_celery, monkeypatch
):
    """
    Eager Celery tick uses its own SessionLocal — point DATABASE_URL at the
    same in-memory DB is impractical; invoke the service path with db_session
    and only assert the task is registered + heartbeat works.

    Full gate coverage lives in test_queue_scheduler.py.
    """
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    get_settings.cache_clear()

    draft, _ = content_service.create_draft(
        db_session,
        ContentDraftCreate(
            body=GOOD_BODY,
            format="tweet",
            language="en",
            metadata={"sources": GOOD_SOURCES},
        ),
    )
    await quality_service.run_quality_on_draft(db_session, draft.id)
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    queue_service.enqueue_draft(db_session, draft.id, scheduled_at=past, actor="test")
    db_session.commit()

    # Task object is importable and bound to celery app.
    assert process_publish_queue_item.name == "grok_x.process_publish_queue_item"
    assert scheduler_tick.name == "grok_x.scheduler_tick"
    assert research_to_draft_tick.name == "grok_x.research_to_draft_tick"
    assert "publishing-queue-tick" in celery_app.conf.beat_schedule
    assert "research-to-draft-tick" in celery_app.conf.beat_schedule
    draft_entry = celery_app.conf.beat_schedule["research-to-draft-tick"]
    assert draft_entry["task"] == "grok_x.research_to_draft_tick"
    assert float(draft_entry["schedule"]) >= 60.0

    settings = Settings(_env_file=None)
    assert settings.publishing_allowed() is False
    assert settings.draft_schedule_enabled is True
    assert settings.draft_schedule_interval_seconds == 900
    get_settings.cache_clear()


def test_research_to_draft_task_registered(eager_celery):
    """Beat schedule + task name wiring for offline draft generation."""
    assert research_to_draft_tick.name == "grok_x.research_to_draft_tick"
    assert "research-to-draft-tick" in celery_app.conf.beat_schedule
    assert (
        celery_app.conf.beat_schedule["research-to-draft-tick"]["task"]
        == "grok_x.research_to_draft_tick"
    )
