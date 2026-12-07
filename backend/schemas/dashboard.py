"""Dashboard overview and settings schemas."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from backend.schemas.publishing import SafetyStatus


class CountByStatus(BaseModel):
    status: str
    count: int


class OverviewCounts(BaseModel):
    agents: int = 0
    agent_runs: int = 0
    research_items: int = 0
    content_drafts: int = 0
    quality_checks: int = 0
    queue_items: int = 0
    published_posts: int = 0
    audit_logs: int = 0
    affiliate_products: int = 0
    digital_products: int = 0


class DashboardOverview(BaseModel):
    """Operational overview — system counts, not fabricated X account metrics."""

    counts: OverviewCounts
    drafts_by_status: list[CountByStatus] = Field(default_factory=list)
    queue_by_status: list[CountByStatus] = Field(default_factory=list)
    recent_agent_run_statuses: list[CountByStatus] = Field(default_factory=list)
    safety: SafetyStatus
    monetization_eligibility: Optional[dict[str, Any]] = None
    notes: list[str] = Field(
        default_factory=lambda: [
            "Counts reflect local system state only.",
            "Do not treat zeros as live X analytics.",
            "Revenue and impressions appear only under /api/analytics with actual vs estimated separation.",
            "VN monetization eligibility is unverified until the user confirms.",
        ]
    )


class DashboardSettings(BaseModel):
    """Settings / flags surface for the dashboard."""

    safety: SafetyStatus
    app_name: str
    app_env: str
    daily_post_limit: int
    daily_ai_budget_usd: float
    quality_score_min: int
    duplicate_similarity_threshold: float
    xai_live_calls: bool
    xai_key_configured: bool
    x_client_id_configured: bool
    x_account_id_configured: bool
    affiliate_network_configured: bool = False
    digital_storefront_configured: bool = False
    monetization_eligibility_status: str = "unverified"
    monetization_eligibility_region: str = "VN"
    x_monetization_eligibility: str = "unverified"
    feature_flags: dict[str, Any] = Field(default_factory=dict)
    credentials_note: str = (
        "X / affiliate / storefront credentials are read from environment only. "
        "Missing tokens are reported as not configured — never invented."
    )
    kill_switch_setting: Optional[dict[str, Any]] = None
