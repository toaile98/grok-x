"""Scheduler tick — select due queue items and dispatch Celery jobs safely."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from backend.config import Settings, get_settings
from backend.services.audit import write_audit_log
from backend.services.queue import list_due_queue_items, scheduler_tick_gate
from backend.services.safety import is_kill_switch_active, safety_snapshot


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def run_scheduler_tick(
    session: Session,
    *,
    actor: str = "scheduler",
    settings: Settings | None = None,
    limit: int = 20,
    dispatch: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    Periodic tick used by Celery beat / worker.

    When Kill Switch is on or AUTO_PUBLISH_ENABLED is false:
    - does not delete queue content
    - does not dispatch publish jobs
    - records a tick audit with reason
    """
    settings = settings or get_settings()
    now = now or _utcnow()
    snapshot = safety_snapshot(session, settings)
    allowed, reason = scheduler_tick_gate(session, settings)
    due = list_due_queue_items(session, now=now, limit=limit)

    result: dict[str, Any] = {
        "tick_at": now.isoformat(),
        "allowed": allowed,
        "reason": reason if not allowed else "ok",
        "due_count": len(due),
        "dispatched": [],
        "skipped": [],
        "safety": snapshot,
        "kill_switch_active": is_kill_switch_active(session, settings),
    }

    if not allowed:
        for item in due:
            result["skipped"].append(
                {
                    "queue_item_id": str(item.id),
                    "status": item.status,
                    "reason": reason,
                }
            )
        write_audit_log(
            session,
            action="scheduler.tick",
            actor=actor,
            entity_type="publishing_queue",
            entity_id=None,
            details={
                "allowed": False,
                "reason": reason,
                "due_count": len(due),
                "dispatched_count": 0,
                "kill_switch_active": result["kill_switch_active"],
                "auto_publish_enabled": settings.auto_publish_enabled,
            },
        )
        return result

    dispatched_ids: list[str] = []
    for item in due:
        if item.status == "published":
            result["skipped"].append(
                {
                    "queue_item_id": str(item.id),
                    "status": item.status,
                    "reason": "already published",
                }
            )
            continue
        if dispatch:
            # Lazy import avoids circular import with workers ↔ services.
            from backend.workers.tasks import process_publish_queue_item

            process_publish_queue_item.delay(str(item.id))
            dispatched_ids.append(str(item.id))
            result["dispatched"].append(str(item.id))
        else:
            result["skipped"].append(
                {
                    "queue_item_id": str(item.id),
                    "status": item.status,
                    "reason": "dispatch=false (dry tick)",
                }
            )

    write_audit_log(
        session,
        action="scheduler.tick",
        actor=actor,
        entity_type="publishing_queue",
        entity_id=None,
        details={
            "allowed": True,
            "reason": "ok",
            "due_count": len(due),
            "dispatched_count": len(dispatched_ids),
            "dispatched": dispatched_ids,
            "kill_switch_active": False,
            "auto_publish_enabled": settings.auto_publish_enabled,
        },
    )
    return result


def queue_item_ids_from_tick(tick: dict[str, Any]) -> list[UUID]:
    return [UUID(x) for x in tick.get("dispatched") or []]
