"""Analytics APIs — actual vs estimated metrics kept strictly separate."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.schemas.analytics import (
    AnalyticsSummary,
    PostMetricRead,
    PublishedPostRead,
    RevenueRecordRead,
)
from backend.services import analytics as analytics_service

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/summary", response_model=AnalyticsSummary)
def analytics_summary(db: Session = Depends(get_db)) -> AnalyticsSummary:
    """
    Return actual authorized metrics and estimated bucket separately.

    Estimated monetization is unavailable by design in Phase 5 — no fake claims.
    Stub/demo post_metrics sources are excluded from actual engagement totals.
    """
    return analytics_service.build_analytics_summary(db)


@router.get("/posts", response_model=list[PublishedPostRead])
def list_posts(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[PublishedPostRead]:
    rows = analytics_service.list_published_posts(db, limit=limit)
    return [analytics_service.to_published_post_read(r) for r in rows]


@router.get("/metrics", response_model=list[PostMetricRead])
def list_metrics(
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[PostMetricRead]:
    """Raw post metric rows with is_authorized_actual flag per source."""
    return analytics_service.list_post_metrics(db, limit=limit)


@router.get("/revenue", response_model=list[RevenueRecordRead])
def list_revenue(
    actual_only: bool | None = Query(
        default=True,
        description="True=only is_actual records; False=non-actual; omit/null for all",
    ),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[RevenueRecordRead]:
    rows = analytics_service.list_revenue_records(db, actual_only=actual_only, limit=limit)
    return [analytics_service.to_revenue_record_read(r) for r in rows]
