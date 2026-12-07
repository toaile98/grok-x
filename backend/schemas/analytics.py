"""Analytics schemas — actual metrics never mixed with estimates."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class MetricSeriesPoint(BaseModel):
    label: str
    value: float | int


class ActualEngagementTotals(BaseModel):
    """Sums from post_metrics rows whose source is an authorized capture path."""

    impressions: int = 0
    likes: int = 0
    reposts: int = 0
    replies: int = 0
    metric_rows: int = 0
    sources: list[str] = Field(default_factory=list)


class ActualRevenueTotals(BaseModel):
    """Sums from revenue_records where is_actual=true only."""

    gross_amount: Decimal = Decimal("0")
    fees: Decimal = Decimal("0")
    refunds: Decimal = Decimal("0")
    net_amount: Decimal = Decimal("0")
    currency: str = "USD"
    record_count: int = 0


class ActualAnalytics(BaseModel):
    kind: Literal["actual"] = "actual"
    available: bool
    published_posts: int = 0
    engagement: ActualEngagementTotals = Field(default_factory=ActualEngagementTotals)
    revenue: ActualRevenueTotals = Field(default_factory=ActualRevenueTotals)
    note: str = (
        "Actual metrics come only from persisted authorized captures "
        "(published_posts, post_metrics with authorized source, revenue_records.is_actual=true)."
    )


class EstimatedAnalytics(BaseModel):
    kind: Literal["estimated"] = "estimated"
    available: bool = False
    note: str = (
        "No estimated monetization or engagement figures are published in Phase 5. "
        "Estimates are never shown as live account results."
    )
    placeholders: dict[str, Any] = Field(default_factory=dict)


class AnalyticsSummary(BaseModel):
    """Top-level analytics payload with hard separation of actual vs estimated."""

    actual: ActualAnalytics
    estimated: EstimatedAnalytics
    disclaimer: str = (
        "Do not display fabricated sample values as live account metrics. "
        "Demo/stub rows are excluded from actual engagement totals."
    )
    generated_at: datetime


class PostMetricRead(BaseModel):
    id: UUID
    published_post_id: UUID
    impressions: int
    likes: int
    reposts: int
    replies: int
    captured_at: datetime
    source: str
    is_authorized_actual: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RevenueRecordRead(BaseModel):
    id: UUID
    source: str
    gross_amount: Decimal
    fees: Decimal
    refunds: Decimal
    net_amount: Decimal
    currency: str
    recorded_at: datetime
    is_actual: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PublishedPostRead(BaseModel):
    id: UUID
    content_draft_id: Optional[UUID] = None
    queue_item_id: Optional[UUID] = None
    x_post_id: str
    published_at: datetime
    source: str = "x_api"
    posted_url: Optional[str] = None
    note: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
