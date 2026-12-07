"""Analytics helpers — keep actual authorized metrics separate from estimates."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models import PostMetric, PublishedPost, RevenueRecord
from backend.schemas.analytics import (
    ActualAnalytics,
    ActualEngagementTotals,
    ActualRevenueTotals,
    AnalyticsSummary,
    EstimatedAnalytics,
    PostMetricRead,
    PublishedPostRead,
    RevenueRecordRead,
)

# Only these post_metrics.source values count as authorized actual engagement.
# "stub" / "demo" / unknown sources are excluded from actual totals.
AUTHORIZED_METRIC_SOURCES = frozenset({"x_api", "x_official_api", "authorized_api"})


def is_authorized_metric_source(source: str) -> bool:
    return (source or "").strip().lower() in AUTHORIZED_METRIC_SOURCES


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def build_analytics_summary(session: Session) -> AnalyticsSummary:
    published_count = int(
        session.scalar(select(func.count()).select_from(PublishedPost)) or 0
    )

    metric_rows = list(session.scalars(select(PostMetric)))
    authorized = [m for m in metric_rows if is_authorized_metric_source(m.source)]
    sources = sorted({m.source for m in authorized})
    engagement = ActualEngagementTotals(
        impressions=sum(m.impressions for m in authorized),
        likes=sum(m.likes for m in authorized),
        reposts=sum(m.reposts for m in authorized),
        replies=sum(m.replies for m in authorized),
        metric_rows=len(authorized),
        sources=sources,
    )

    revenue_rows = list(
        session.scalars(select(RevenueRecord).where(RevenueRecord.is_actual.is_(True)))
    )
    revenue = ActualRevenueTotals(
        gross_amount=sum((r.gross_amount for r in revenue_rows), Decimal("0")),
        fees=sum((r.fees for r in revenue_rows), Decimal("0")),
        refunds=sum((r.refunds for r in revenue_rows), Decimal("0")),
        net_amount=sum((r.net_amount for r in revenue_rows), Decimal("0")),
        currency=revenue_rows[0].currency if revenue_rows else "USD",
        record_count=len(revenue_rows),
    )

    has_actual_signal = (
        published_count > 0 or engagement.metric_rows > 0 or revenue.record_count > 0
    )
    actual = ActualAnalytics(
        available=has_actual_signal,
        published_posts=published_count,
        engagement=engagement,
        revenue=revenue,
    )
    if not has_actual_signal:
        actual.note = (
            "No authorized actual engagement or revenue captures yet. "
            "Published post count is zero; stub/demo metric rows are excluded."
        )

    estimated = EstimatedAnalytics(
        available=False,
        note=(
            "Estimated monetization/engagement is intentionally unavailable. "
            "Phase 6 does not invent projections, commissions, or fake revenue."
        ),
        placeholders={},
    )

    return AnalyticsSummary(
        actual=actual,
        estimated=estimated,
        generated_at=_utcnow(),
    )


def list_published_posts(session: Session, *, limit: int = 50) -> list[PublishedPost]:
    stmt = select(PublishedPost).order_by(PublishedPost.published_at.desc()).limit(limit)
    return list(session.scalars(stmt))


def list_post_metrics(session: Session, *, limit: int = 100) -> list[PostMetricRead]:
    rows = list(
        session.scalars(select(PostMetric).order_by(PostMetric.captured_at.desc()).limit(limit))
    )
    return [
        PostMetricRead(
            id=row.id,
            published_post_id=row.published_post_id,
            impressions=row.impressions,
            likes=row.likes,
            reposts=row.reposts,
            replies=row.replies,
            captured_at=row.captured_at,
            source=row.source,
            is_authorized_actual=is_authorized_metric_source(row.source),
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


def list_revenue_records(
    session: Session,
    *,
    actual_only: bool | None = None,
    limit: int = 100,
) -> list[RevenueRecord]:
    stmt = select(RevenueRecord).order_by(RevenueRecord.recorded_at.desc()).limit(limit)
    if actual_only is True:
        stmt = stmt.where(RevenueRecord.is_actual.is_(True))
    elif actual_only is False:
        stmt = stmt.where(RevenueRecord.is_actual.is_(False))
    return list(session.scalars(stmt))


def to_published_post_read(row: PublishedPost) -> PublishedPostRead:
    return PublishedPostRead.model_validate(row)


def to_revenue_record_read(row: RevenueRecord) -> RevenueRecordRead:
    return RevenueRecordRead.model_validate(row)
