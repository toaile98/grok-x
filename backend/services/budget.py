"""Daily AI budget tracking — stop new AI work when exceeded (blueprint §14)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import Settings, get_settings
from backend.models import SystemSetting
from backend.services.audit import write_audit_log

AI_BUDGET_SETTING_KEY = "ai_budget_daily"


def _get_setting(session: Session, key: str) -> SystemSetting | None:
    return session.scalar(select(SystemSetting).where(SystemSetting.key == key))


def _utc_today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _empty_budget_value(day: str | None = None) -> dict[str, Any]:
    return {
        "day": day or _utc_today(),
        "spent_usd": 0.0,
        "entries": [],
    }


def get_budget_state(
    session: Session | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Return today's spent amount vs configured daily limit."""
    settings = settings or get_settings()
    limit = float(settings.daily_ai_budget_usd)
    today = _utc_today()
    spent = 0.0
    day = today
    if session is not None:
        row = _get_setting(session, AI_BUDGET_SETTING_KEY)
        value = dict(row.value or {}) if row is not None else {}
        day = str(value.get("day") or today)
        if day != today:
            spent = 0.0
            day = today
        else:
            spent = float(value.get("spent_usd") or 0.0)
    remaining = max(0.0, limit - spent)
    exceeded = spent >= limit
    return {
        "day": day,
        "spent_usd": round(spent, 6),
        "limit_usd": limit,
        "remaining_usd": round(remaining, 6),
        "exceeded": exceeded,
        "ai_work_allowed": not exceeded,
    }


def ai_work_allowed(
    session: Session | None = None,
    settings: Settings | None = None,
) -> tuple[bool, str]:
    """Whether new Research/Content AI work may proceed under the daily budget."""
    state = get_budget_state(session, settings)
    if state["exceeded"]:
        return (
            False,
            f"daily AI budget exceeded ({state['spent_usd']}/{state['limit_usd']} USD)",
        )
    return True, "ok"


def record_ai_spend(
    session: Session,
    amount_usd: float,
    *,
    actor: str = "system",
    reason: str = "ai_work",
    settings: Settings | None = None,
) -> dict[str, Any]:
    """
    Increment today's AI spend. Callers should check ai_work_allowed first.

    Persists under system_settings.ai_budget_daily. Resets automatically on UTC day change.
    """
    settings = settings or get_settings()
    amount = max(0.0, float(amount_usd))
    today = _utc_today()
    row = _get_setting(session, AI_BUDGET_SETTING_KEY)
    if row is None:
        value = _empty_budget_value(today)
        row = SystemSetting(
            key=AI_BUDGET_SETTING_KEY,
            value=value,
            description="Daily AI spend counter (UTC day)",
        )
        session.add(row)
    else:
        value = dict(row.value or {})
        if str(value.get("day") or "") != today:
            value = _empty_budget_value(today)
        row.value = value
        session.add(row)

    value = dict(row.value or {})
    spent = float(value.get("spent_usd") or 0.0) + amount
    entries = list(value.get("entries") or [])
    entries.append(
        {
            "at": datetime.now(timezone.utc).isoformat(),
            "amount_usd": amount,
            "reason": reason,
            "actor": actor,
        }
    )
    # Keep last 50 entries to avoid unbounded growth in SQLite tests.
    value["day"] = today
    value["spent_usd"] = spent
    value["entries"] = entries[-50:]
    row.value = value
    session.add(row)
    session.flush()

    state = get_budget_state(session, settings)
    write_audit_log(
        session,
        action="budget.ai_spend",
        actor=actor,
        entity_type="system_settings",
        entity_id=AI_BUDGET_SETTING_KEY,
        details={"amount_usd": amount, "reason": reason, **state},
    )
    return state


def set_ai_spend_for_tests(
    session: Session,
    spent_usd: float,
    *,
    day: str | None = None,
) -> dict[str, Any]:
    """Test helper — set absolute spent amount for the given UTC day."""
    today = day or _utc_today()
    row = _get_setting(session, AI_BUDGET_SETTING_KEY)
    value = {
        "day": today,
        "spent_usd": float(spent_usd),
        "entries": [],
    }
    if row is None:
        row = SystemSetting(
            key=AI_BUDGET_SETTING_KEY,
            value=value,
            description="Daily AI spend counter (UTC day)",
        )
        session.add(row)
    else:
        row.value = value
        session.add(row)
    session.flush()
    return get_budget_state(session)
