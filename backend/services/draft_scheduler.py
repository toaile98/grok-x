"""Periodic offline research → draft generation (never publishes to X)."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.config import Settings, get_settings
from backend.schemas.pipeline import PipelineRequest
from backend.services.audit import write_audit_log
from backend.services.budget import ai_work_allowed
from backend.services.pipeline import run_research_to_draft
from backend.services.safety import is_kill_switch_active
from backend.services.topics import TopicSelection, select_scheduled_topic


def build_scheduled_topic(settings: Settings | None = None, *, now=None) -> str:
    """
    Back-compat helper: return the title of the next curated topic.

    Prefer ``pick_scheduled_topic`` which also returns language metadata.
    The ``now`` argument is accepted for older call sites and ignored.
    """
    _ = settings, now
    selection = select_scheduled_topic()
    return selection.title


def pick_scheduled_topic(
    session: Session | None = None,
    *,
    language: str | None = None,
    settings: Settings | None = None,
) -> TopicSelection:
    """Pick the next curated AI/tech topic/language pair without recent repeats."""
    settings = settings or get_settings()
    forced = (language or settings.draft_default_language or "").strip().lower() or None
    return select_scheduled_topic(session, language=forced)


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
    language: str | None = None,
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
        "language": language,
        "topic_id": None,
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

    excluded: list[str] = []
    pipeline = None
    chosen_topic = topic
    chosen_language = language
    last_error: str | None = None

    for attempt in range(5):
        selection: TopicSelection | None = None
        if topic and attempt == 0:
            chosen_topic = topic
            chosen_language = language
        else:
            selection = select_scheduled_topic(
                session,
                language=(language or settings.draft_default_language or "").strip().lower()
                or None,
                exclude_topic_ids=excluded,
                tick_index=attempt,
            )
            chosen_topic = selection.title
            chosen_language = selection.language
            result["topic_id"] = selection.topic_id
            excluded.append(selection.topic_id)

        result["topic"] = chosen_topic
        result["language"] = chosen_language

        try:
            pipeline = await run_research_to_draft(
                session,
                PipelineRequest(
                    topic=chosen_topic,
                    language=chosen_language,
                    persist=True,
                    force_duplicate=False,
                ),
            )
        except HTTPException as exc:
            detail = exc.detail
            if isinstance(detail, dict):
                halt_reason = str(detail.get("message") or detail)
                dup = detail.get("duplicate")
            else:
                halt_reason = str(detail)
                dup = None
            last_error = halt_reason
            # Retry with another curated topic when duplicate content is detected.
            if dup or "duplicate" in halt_reason.lower():
                continue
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

        if pipeline.halted and (pipeline.halt_reason or "").lower().startswith("duplicate"):
            last_error = pipeline.halt_reason
            continue
        break
    else:
        result.update(
            {
                "halted": True,
                "halt_reason": last_error or "duplicate draft",
                "reason": last_error or "duplicate draft",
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

    assert pipeline is not None
    draft = pipeline.content_draft
    research = pipeline.research_item
    draft_language = None
    if draft is not None:
        draft_language = draft.language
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
            "language": draft_language or chosen_language,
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
