"""Kill Switch / AUTO_PUBLISH_ENABLED helpers for job and API paths."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import Settings, get_settings
from backend.models import SystemSetting
from backend.services.audit import write_audit_log
from backend.services.budget import get_budget_state

KILL_SWITCH_SETTING_KEY = "kill_switch"


def get_system_setting(session: Session, key: str) -> SystemSetting | None:
    return session.scalar(select(SystemSetting).where(SystemSetting.key == key))


def is_kill_switch_active(
    session: Session | None = None,
    settings: Settings | None = None,
) -> bool:
    """
    Fail-closed kill switch.

    Active when env KILL_SWITCH=true OR persisted system_settings.kill_switch.enabled.
    """
    settings = settings or get_settings()
    if settings.kill_switch:
        return True
    if session is None:
        return False
    row = get_system_setting(session, KILL_SWITCH_SETTING_KEY)
    if row is None:
        return False
    value = row.value or {}
    return bool(value.get("enabled"))


def publishing_jobs_allowed(
    session: Session | None = None,
    settings: Settings | None = None,
) -> tuple[bool, str]:
    """Whether new publishing job dispatches may proceed."""
    settings = settings or get_settings()
    if is_kill_switch_active(session, settings):
        return False, "KILL_SWITCH is active — refusing publish"
    if not settings.auto_publish_enabled:
        return False, "AUTO_PUBLISH_ENABLED=false — refusing publish"
    return True, "ok"


def safety_snapshot(
    session: Session | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    kill = is_kill_switch_active(session, settings)
    budget = get_budget_state(session, settings)
    return {
        "auto_publish_enabled": settings.auto_publish_enabled,
        "kill_switch_env": settings.kill_switch,
        "kill_switch_active": kill,
        "publishing_jobs_allowed": settings.auto_publish_enabled and not kill,
        "affiliate_enabled": settings.affiliate_enabled,
        "daily_post_limit": settings.daily_post_limit,
        "x_credentials_configured": settings.x_credentials_configured(),
        "monetization_eligibility_status": settings.monetization_eligibility_status,
        "monetization_eligibility_region": settings.monetization_eligibility_region,
        "x_monetization_eligibility": settings.x_monetization_eligibility,
        "affiliate_network_configured": settings.affiliate_network_configured(),
        "digital_storefront_configured": settings.digital_storefront_configured(),
        "ai_budget_exceeded": bool(budget.get("exceeded")),
        "ai_work_allowed": bool(budget.get("ai_work_allowed")),
    }


def set_kill_switch(
    session: Session,
    *,
    enabled: bool,
    actor: str = "system",
    settings: Settings | None = None,
) -> dict[str, Any]:
    """
    Persist Kill Switch via system_settings.

    Does not delete queued content. Env KILL_SWITCH=true still overrides as active.
    """
    settings = settings or get_settings()
    row = get_system_setting(session, KILL_SWITCH_SETTING_KEY)
    if row is None:
        row = SystemSetting(
            key=KILL_SWITCH_SETTING_KEY,
            value={"enabled": bool(enabled)},
            description="Runtime Kill Switch — pauses new publishing dispatches",
        )
        session.add(row)
    else:
        row.value = {**(row.value or {}), "enabled": bool(enabled)}
        session.add(row)
    session.flush()

    write_audit_log(
        session,
        action="safety.kill_switch",
        actor=actor,
        entity_type="system_settings",
        entity_id=KILL_SWITCH_SETTING_KEY,
        details={
            "enabled": bool(enabled),
            "kill_switch_env": settings.kill_switch,
            "kill_switch_active": is_kill_switch_active(session, settings),
        },
    )
    return safety_snapshot(session, settings)
