"""Periodic offline research → draft generation (never publishes to X)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.config import Settings, get_settings
from backend.schemas.pipeline import PipelineRequest
from backend.services.audit import write_audit_log
from backend.services.budget import ai_work_allowed
from backend.services.pipeline import run_research_to_draft
from backend.services.safety import is_kill_switch_active


def build_scheduled_topic(settings: Settings | None = None, *, now: datetime | None = None) -> str:
    """
    Build a unique-enough topic for local stub generators.

    Timestamp suffix avoids exact content_key / body collisions across ticks.
    """
    settings = settings or get_settings()
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%d-%H%M")
    prefix = (settings.draft_schedule_topic_prefix or "local scheduled draft").strip()
    return f"{prefix} {stamp}"


def draft_schedule_gate(
    session: Session | None = None,
    settings: Settings | None = None,
) -> tuple[bool, str]:
    """
    Whether the scheduled research→draft job may run.

    Respects Kill Switch and daily AI budget. Does NOT require AUTO_PUBLISH —
    this path never posts to X.
    """
    settings = settings or get_settings()
    if not settings.draft_schedule_enabled:
        return False, "DRAFT_SCHEDULE_ENABLED=false — skipping scheduled draft"
    if is_kill_switch_active(session, settings):
        return False, "KILL_SWITCH is active — skipping scheduled draft"
    allowed, reason = ai_work_allowed(session, settings)
    if not allowed:
        return False, reason
    return True, "ok"


async def run_draft_schedule_tick(
    session: Session,
    *,
    actor: str = "celery:research_to_draft_tick",
    topic: str | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """
    Run one offline research→draft cycle.

    Never enqueues publish or calls the Official X API. AUTO_PUBLISH_ENABLED
    may remain false; this path ignores it except to record the flag in the result.
    """
    settings = settings or get_settings()
    allowed, reason = draft_schedule_gate(session, settings)
    result: dict[str, Any] = {
        "allowed": allowed,
        "reason": reason,
        "topic": topic,
        "auto_publish_enabled": settings.auto_publish_enabled,
        "published": False,
        "halted": False,
        "draft_id": None,
        "research_item_id": None,
        "research_run_id": None,
        "content_run_id": None,
    }

    if not allowed:
        write_audit_log(
            session,
            action="draft_scheduler.tick_skipped",
            actor=actor,
            entity_type="draft_scheduler",
            details=result,
        )
        return result

    chosen_topic = topic or build_scheduled_topic(settings)
    result["topic"] = chosen_topic

    try:
        pipeline = await run_research_to_draft(
            session,
            PipelineRequest(topic=chosen_topic, persist=True, force_duplicate=False),
        )
    except HTTPException as exc:
        detail = exc.detail
        if isinstance(detail, dict):
            halt_reason = str(detail.get("message") or detail)
        else:
            halt_reason = str(detail)
        result.update(
            {
                "halted": True,
                "halt_reason": halt_reason,
                "reason": halt_reason,
            }
        )
        write_audit_log(
            session,
            action="draft_scheduler.tick_halted",
            actor=actor,
            entity_type="draft_scheduler",
            details=result,
        )
        return result
    except Exception as exc:  # noqa: BLE001 — surface as structured tick result
        result.update(
            {
                "halted": True,
                "halt_reason": str(exc),
                "reason": str(exc),
            }
        )
        write_audit_log(
            session,
            action="draft_scheduler.tick_failed",
            actor=actor,
            entity_type="draft_scheduler",
            details=result,
        )
        return result

    draft = pipeline.content_draft
    research = pipeline.research_item
    result.update(
        {
            "halted": pipeline.halted,
            "halt_reason": pipeline.halt_reason,
            "recommendation": pipeline.recommendation,
            "draft_id": str(draft.id) if draft is not None else None,
            "research_item_id": str(research.id) if research is not None else None,
            "research_run_id": str(pipeline.research_run_id)
            if pipeline.research_run_id
            else None,
            "content_run_id": str(pipeline.content_run_id) if pipeline.content_run_id else None,
            "auto_publish_enabled": pipeline.auto_publish_enabled,
            "published": False,
            "reason": pipeline.halt_reason or "ok",
        }
    )
    write_audit_log(
        session,
        action="draft_scheduler.tick",
        actor=actor,
        entity_type="content_drafts",
        entity_id=result.get("draft_id"),
        details=result,
    )
    return result
