"""Audit log persistence for quality and publishing actions."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import AuditLog


def write_audit_log(
    session: Session,
    *,
    action: str,
    actor: str = "system",
    entity_type: str | None = None,
    entity_id: str | UUID | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Persist an audit event. Never pass secrets in details."""
    safe_details = dict(details or {})
    for key in list(safe_details):
        lowered = key.lower()
        if any(token in lowered for token in ("secret", "token", "password", "authorization")):
            safe_details[key] = "[redacted]"

    entry = AuditLog(
        actor=actor,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        details=safe_details,
    )
    session.add(entry)
    session.flush()
    return entry


def list_audit_logs(
    session: Session,
    *,
    action: str | None = None,
    entity_type: str | None = None,
    limit: int = 50,
) -> list[AuditLog]:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    return list(session.scalars(stmt))
