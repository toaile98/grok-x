"""Celery tasks for publishing queue, scheduler ticks, and offline drafts."""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from uuid import UUID

from backend.config import get_settings
from backend.db import SessionLocal, configure_session_factory, reset_engine_cache
from backend.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


def _run_async(coro):  # type: ignore[no-untyped-def]
    """Run an async coroutine from a sync Celery worker process."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # Nested / eager contexts — create a fresh loop.
            return asyncio.run(coro)
        return loop.run_until_complete(coro)
    except RuntimeError:
        return asyncio.run(coro)


@celery_app.task(name="grok_x.process_publish_queue_item", bind=True, max_retries=0)
def process_publish_queue_item(self, queue_item_id: str) -> dict[str, Any]:  # noqa: ANN001
    """
    Process a single publishing_queue item.

    Always re-checks Kill Switch / AUTO_PUBLISH_ENABLED / credentials.
    Never invents X credentials; refuses when missing.
    """
    get_settings.cache_clear()
    reset_engine_cache()
    configure_session_factory()
    session = SessionLocal()
    try:
        from backend.services.publishing import process_queue_item

        result = _run_async(
            process_queue_item(
                session,
                UUID(queue_item_id),
                actor="celery:process_publish_queue_item",
            )
        )
        session.commit()
        payload = result.model_dump(mode="json")
        logger.info(
            "queue item %s processed status=%s published=%s",
            queue_item_id,
            payload.get("status"),
            payload.get("published"),
        )
        return payload
    except Exception:
        session.rollback()
        logger.exception("failed processing queue item %s", queue_item_id)
        raise
    finally:
        session.close()


@celery_app.task(name="grok_x.scheduler_tick", bind=True, max_retries=0)
def scheduler_tick(self, limit: int = 20, dispatch: bool = True) -> dict[str, Any]:  # noqa: ANN001
    """
    Periodic scheduler beat task.

    When flags block publishing, due items are skipped (not deleted) and audited.
    """
    get_settings.cache_clear()
    reset_engine_cache()
    configure_session_factory()
    session = SessionLocal()
    try:
        from backend.services.scheduler import run_scheduler_tick

        result = run_scheduler_tick(
            session,
            actor="celery:scheduler_tick",
            limit=limit,
            dispatch=dispatch,
        )
        session.commit()
        logger.info(
            "scheduler tick allowed=%s due=%s dispatched=%s",
            result.get("allowed"),
            result.get("due_count"),
            len(result.get("dispatched") or []),
        )
        return result
    except Exception:
        session.rollback()
        logger.exception("scheduler tick failed")
        raise
    finally:
        session.close()


@celery_app.task(name="grok_x.research_to_draft_tick", bind=True, max_retries=0)
def research_to_draft_tick(self, topic: str | None = None) -> dict[str, Any]:  # noqa: ANN001
    """
    Periodic offline research → content draft.

    Respects Kill Switch and AI budget. Never auto-publishes to X regardless of
    AUTO_PUBLISH_ENABLED (local-first stub generators work without XAI_API_KEY).
    """
    get_settings.cache_clear()
    reset_engine_cache()
    configure_session_factory()
    session = SessionLocal()
    try:
        from backend.services.draft_scheduler import run_draft_schedule_tick

        result = _run_async(
            run_draft_schedule_tick(
                session,
                actor="celery:research_to_draft_tick",
                topic=topic,
            )
        )
        session.commit()
        logger.info(
            "research-to-draft tick allowed=%s halted=%s draft_id=%s published=%s",
            result.get("allowed"),
            result.get("halted"),
            result.get("draft_id"),
            result.get("published"),
        )
        return result
    except Exception:
        session.rollback()
        logger.exception("research-to-draft tick failed")
        raise
    finally:
        session.close()
