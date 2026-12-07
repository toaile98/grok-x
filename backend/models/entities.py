"""Core + stub monetization entities from blueprint §7."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.db_types import PortableJSON
from backend.models.base import Base, TimestampMixin, utcnow


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


class Agent(Base, TimestampMixin):
    """Agent configuration registry."""

    __tablename__ = "agents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    agent_type: Mapped[str] = mapped_column(String(64), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v0")
    config: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False, default=dict)

    runs: Mapped[list[AgentRun]] = relationship(back_populates="agent")


class AgentRun(Base, TimestampMixin):
    """Execution history for an agent invocation."""

    __tablename__ = "agent_runs"
    __table_args__ = (Index("ix_agent_runs_agent_id_created_at", "agent_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    agent_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    input_payload: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False, default=dict)
    output_payload: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False, default=dict)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    agent: Mapped[Agent] = relationship(back_populates="runs")


class ResearchItem(Base, TimestampMixin):
    """Topics, facts and sources collected by Research Agent."""

    __tablename__ = "research_items"
    __table_args__ = (Index("ix_research_items_status", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    topic: Mapped[str] = mapped_column(String(512), nullable=False)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sources: Mapped[list[Any]] = mapped_column(PortableJSON, nullable=False, default=list)
    evidence: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="new")
    agent_run_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("agent_runs.id", ondelete="SET NULL"), nullable=True
    )


class ContentDraft(Base, TimestampMixin):
    """Draft content with versioning metadata."""

    __tablename__ = "content_drafts"
    __table_args__ = (
        Index("ix_content_drafts_status", "status"),
        Index("ix_content_drafts_body_hash", "body_hash"),
        UniqueConstraint("content_key", "version", name="uq_content_drafts_key_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    content_key: Mapped[str] = mapped_column(String(128), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    format: Mapped[str] = mapped_column(String(32), nullable=False, default="tweet")
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    research_item_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("research_items.id", ondelete="SET NULL"), nullable=True
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", PortableJSON, nullable=False, default=dict
    )
    body_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class QualityCheck(Base, TimestampMixin):
    """Validation results for a content draft."""

    __tablename__ = "quality_checks"
    __table_args__ = (Index("ix_quality_checks_draft_id", "content_draft_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    content_draft_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("content_drafts.id", ondelete="CASCADE"), nullable=False
    )
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    decision: Mapped[str] = mapped_column(String(32), nullable=False, default="REJECTED")
    checks: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False, default=dict)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class PublishingQueueItem(Base, TimestampMixin):
    """Scheduled publishing jobs (idempotent key enforced)."""

    __tablename__ = "publishing_queue"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_publishing_queue_idempotency"),
        Index("ix_publishing_queue_status_scheduled", "status", "scheduled_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    content_draft_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("content_drafts.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    scheduled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class PublishedPost(Base, TimestampMixin):
    """Published posts — Official X API or local-first manual mark."""

    __tablename__ = "published_posts"
    __table_args__ = (
        UniqueConstraint("x_post_id", name="uq_published_posts_x_post_id"),
        Index("ix_published_posts_source", "source"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    content_draft_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("content_drafts.id", ondelete="SET NULL"), nullable=True
    )
    queue_item_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("publishing_queue.id", ondelete="SET NULL"), nullable=True
    )
    x_post_id: Mapped[str] = mapped_column(String(64), nullable=False)
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    # x_api = Official X API; manual = dashboard "Đánh dấu đã đăng" (no X call)
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="x_api")
    posted_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    raw_response: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False, default=dict)


# --- Monetization stubs (tables exist; logic deferred) ---


class PostMetric(Base, TimestampMixin):
    """Stub: performance metrics for published posts."""

    __tablename__ = "post_metrics"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    published_post_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("published_posts.id", ondelete="CASCADE"), nullable=False
    )
    impressions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    likes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reposts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    replies: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="stub")


class AffiliateProduct(Base, TimestampMixin):
    """Affiliate product catalog — eligibility unverified until user confirms."""

    __tablename__ = "affiliate_products"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    network: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # unverified | unknown | eligible | ineligible — never invent availability
    eligibility_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unverified"
    )
    eligibility_region: Mapped[str] = mapped_column(String(16), nullable=False, default="VN")
    disclosure_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    disclosure_template: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="Affiliate link — I may earn a commission if you purchase through this link.",
    )
    # Only store user-supplied / verified terms — never invent commission rates.
    commission_terms_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tracking_code: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", PortableJSON, nullable=False, default=dict
    )


class AffiliateClick(Base, TimestampMixin):
    """Click tracking (clicks ≠ conversions; never invent conversion revenue)."""

    __tablename__ = "affiliate_clicks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    affiliate_product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("affiliate_products.id", ondelete="CASCADE"), nullable=False
    )
    content_draft_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("content_drafts.id", ondelete="SET NULL"), nullable=True
    )
    clicked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    referrer: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    converted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class DigitalProduct(Base, TimestampMixin):
    """Digital product catalog / briefs — storefront live sync is stubbed."""

    __tablename__ = "digital_products"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    price_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    storefront: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # draft | brief | listed | archived
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    eligibility_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unverified"
    )
    eligibility_region: Mapped[str] = mapped_column(String(16), nullable=False, default="VN")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", PortableJSON, nullable=False, default=dict
    )


class RevenueRecord(Base, TimestampMixin):
    """Stub: actual revenue / fees / refunds (never estimate-as-actual)."""

    __tablename__ = "revenue_records"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    fees: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    refunds: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    net_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    is_actual: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class SystemSetting(Base, TimestampMixin):
    """Key/value system configuration and limits."""

    __tablename__ = "system_settings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    value: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False, default=dict)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class AuditLog(Base, TimestampMixin):
    """Important actions: publishing, config changes, kill switch."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_created_at", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=new_uuid)
    actor: Mapped[str] = mapped_column(String(128), nullable=False, default="system")
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    entity_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    entity_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False, default=dict)
