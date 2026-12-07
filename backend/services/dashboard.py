"""Dashboard overview aggregation from local system tables."""

from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import Settings, get_settings
from backend.models import (
    AffiliateProduct,
    Agent,
    AgentRun,
    AuditLog,
    ContentDraft,
    DigitalProduct,
    PublishedPost,
    PublishingQueueItem,
    QualityCheck,
    ResearchItem,
    SystemSetting,
)
from backend.schemas.dashboard import (
    CountByStatus,
    DashboardOverview,
    DashboardSettings,
    OverviewCounts,
)
from backend.schemas.publishing import SafetyStatus
from backend.services.monetization import build_eligibility_snapshot
from backend.services.safety import KILL_SWITCH_SETTING_KEY, get_system_setting, safety_snapshot


def _count(session: Session, model: type) -> int:
    return int(session.scalar(select(func.count()).select_from(model)) or 0)


def _counts_by_status(session: Session, model: type, column) -> list[CountByStatus]:
    rows = session.execute(select(column, func.count()).group_by(column)).all()
    return [CountByStatus(status=str(status), count=int(count)) for status, count in rows]


def build_overview(session: Session, settings: Settings | None = None) -> DashboardOverview:
    settings = settings or get_settings()
    safety = SafetyStatus.model_validate(safety_snapshot(session, settings))
    counts = OverviewCounts(
        agents=_count(session, Agent),
        agent_runs=_count(session, AgentRun),
        research_items=_count(session, ResearchItem),
        content_drafts=_count(session, ContentDraft),
        quality_checks=_count(session, QualityCheck),
        queue_items=_count(session, PublishingQueueItem),
        published_posts=_count(session, PublishedPost),
        audit_logs=_count(session, AuditLog),
        affiliate_products=_count(session, AffiliateProduct),
        digital_products=_count(session, DigitalProduct),
    )
    recent_runs = list(
        session.scalars(select(AgentRun).order_by(AgentRun.created_at.desc()).limit(50))
    )
    status_counter = Counter(run.status for run in recent_runs)
    eligibility = build_eligibility_snapshot(settings)
    return DashboardOverview(
        counts=counts,
        drafts_by_status=_counts_by_status(session, ContentDraft, ContentDraft.status),
        queue_by_status=_counts_by_status(
            session, PublishingQueueItem, PublishingQueueItem.status
        ),
        recent_agent_run_statuses=[
            CountByStatus(status=status, count=count)
            for status, count in sorted(status_counter.items())
        ],
        safety=safety,
        monetization_eligibility=eligibility.model_dump(),
    )


def build_settings(session: Session, settings: Settings | None = None) -> DashboardSettings:
    settings = settings or get_settings()
    safety = SafetyStatus.model_validate(safety_snapshot(session, settings))
    kill_row = get_system_setting(session, KILL_SWITCH_SETTING_KEY)
    kill_setting: dict[str, Any] | None = None
    if kill_row is not None:
        kill_setting = {
            "key": kill_row.key,
            "value": kill_row.value or {},
            "description": kill_row.description,
        }
    return DashboardSettings(
        safety=safety,
        app_name=settings.app_name,
        app_env=settings.app_env,
        daily_post_limit=settings.daily_post_limit,
        daily_ai_budget_usd=settings.daily_ai_budget_usd,
        quality_score_min=settings.quality_score_min,
        duplicate_similarity_threshold=settings.duplicate_similarity_threshold,
        xai_live_calls=settings.xai_live_calls,
        xai_key_configured=bool(settings.xai_api_key),
        x_client_id_configured=bool(settings.x_client_id),
        x_account_id_configured=bool(settings.x_account_id),
        affiliate_network_configured=settings.affiliate_network_configured(),
        digital_storefront_configured=settings.digital_storefront_configured(),
        monetization_eligibility_status=settings.monetization_eligibility_status,
        monetization_eligibility_region=settings.monetization_eligibility_region,
        x_monetization_eligibility=settings.x_monetization_eligibility,
        feature_flags={
            "AUTO_PUBLISH_ENABLED": settings.auto_publish_enabled,
            "KILL_SWITCH": settings.kill_switch,
            "AFFILIATE_ENABLED": settings.affiliate_enabled,
            "XAI_LIVE_CALLS": settings.xai_live_calls,
        },
        kill_switch_setting=kill_setting,
    )


def list_system_settings(session: Session, limit: int = 100) -> list[SystemSetting]:
    stmt = select(SystemSetting).order_by(SystemSetting.key.asc()).limit(limit)
    return list(session.scalars(stmt))
