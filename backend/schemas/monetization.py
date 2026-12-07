"""Monetization schemas — eligibility unverified; no invented revenue."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from backend.services.disclosure import DEFAULT_DISCLOSURE, normalize_eligibility


EligibilityStatus = Literal["unverified", "unknown", "eligible", "ineligible"]


class EligibilitySnapshot(BaseModel):
    """VN/country eligibility stays unverified until the user confirms."""

    status: EligibilityStatus = "unverified"
    region: str = "VN"
    x_monetization: EligibilityStatus = "unverified"
    affiliate_programs: EligibilityStatus = "unverified"
    digital_storefront: EligibilityStatus = "unverified"
    affiliate_enabled: bool = False
    affiliate_network_configured: bool = False
    digital_storefront_configured: bool = False
    note: str = (
        "Eligibility for Vietnam (VN) is unverified/unknown until the user confirms. "
        "Do not assume X creator monetization or affiliate programs are available."
    )
    required_env_vars: list[str] = Field(default_factory=list)


class AffiliateProductCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=256)
    url: str = Field(..., min_length=1)
    network: str = ""
    active: bool = False
    eligibility_status: EligibilityStatus = "unverified"
    eligibility_region: str = "VN"
    disclosure_required: bool = True
    disclosure_template: str = DEFAULT_DISCLOSURE
    commission_terms_note: Optional[str] = None
    tracking_code: Optional[str] = None
    notes: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("eligibility_status", mode="before")
    @classmethod
    def _norm_eligibility(cls, value: Any) -> str:
        return normalize_eligibility(str(value) if value is not None else None)


class AffiliateProductUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=256)
    url: Optional[str] = None
    network: Optional[str] = None
    active: Optional[bool] = None
    eligibility_status: Optional[EligibilityStatus] = None
    eligibility_region: Optional[str] = None
    disclosure_required: Optional[bool] = None
    disclosure_template: Optional[str] = None
    commission_terms_note: Optional[str] = None
    tracking_code: Optional[str] = None
    notes: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None

    @field_validator("eligibility_status", mode="before")
    @classmethod
    def _norm_eligibility(cls, value: Any) -> Any:
        if value is None:
            return value
        return normalize_eligibility(str(value))


class AffiliateProductRead(BaseModel):
    id: UUID
    name: str
    url: str
    network: str
    active: bool
    eligibility_status: str
    eligibility_region: str
    disclosure_required: bool
    disclosure_template: str
    commission_terms_note: Optional[str] = None
    tracking_code: Optional[str] = None
    notes: Optional[str] = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AffiliateClickCreate(BaseModel):
    affiliate_product_id: UUID
    content_draft_id: Optional[UUID] = None
    referrer: Optional[str] = None
    converted: bool = False


class AffiliateClickRead(BaseModel):
    id: UUID
    affiliate_product_id: UUID
    content_draft_id: Optional[UUID] = None
    clicked_at: datetime
    referrer: Optional[str] = None
    converted: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DigitalProductCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=256)
    description: Optional[str] = None
    price_usd: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    currency: str = "USD"
    storefront: str = ""
    url: str = ""
    status: str = "draft"
    active: bool = False
    eligibility_status: EligibilityStatus = "unverified"
    eligibility_region: str = "VN"
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("eligibility_status", mode="before")
    @classmethod
    def _norm_eligibility(cls, value: Any) -> str:
        return normalize_eligibility(str(value) if value is not None else None)


class DigitalProductUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=256)
    description: Optional[str] = None
    price_usd: Optional[Decimal] = Field(default=None, ge=Decimal("0"))
    currency: Optional[str] = None
    storefront: Optional[str] = None
    url: Optional[str] = None
    status: Optional[str] = None
    active: Optional[bool] = None
    eligibility_status: Optional[EligibilityStatus] = None
    eligibility_region: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None

    @field_validator("eligibility_status", mode="before")
    @classmethod
    def _norm_eligibility(cls, value: Any) -> Any:
        if value is None:
            return value
        return normalize_eligibility(str(value))


class DigitalProductRead(BaseModel):
    id: UUID
    name: str
    description: Optional[str] = None
    price_usd: Decimal
    currency: str
    storefront: str
    url: str
    status: str
    active: bool
    eligibility_status: str
    eligibility_region: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RevenueRecordCreate(BaseModel):
    """Actual revenue only — net must equal gross − fees − refunds."""

    source: str = Field(..., min_length=1, max_length=64)
    gross_amount: Decimal = Field(..., ge=Decimal("0"))
    fees: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    refunds: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    net_amount: Optional[Decimal] = None
    currency: str = "USD"
    is_actual: bool = True
    recorded_at: Optional[datetime] = None

    @model_validator(mode="after")
    def _validate_net(self) -> RevenueRecordCreate:
        expected = self.gross_amount - self.fees - self.refunds
        if self.net_amount is None:
            self.net_amount = expected
        elif self.net_amount != expected:
            raise ValueError(
                f"net_amount ({self.net_amount}) must equal gross − fees − refunds ({expected})"
            )
        if not self.is_actual:
            # Non-actual rows are allowed for bookkeeping but must never be claimed as live.
            pass
        return self


class MonetizationSummary(BaseModel):
    eligibility: EligibilitySnapshot
    affiliate_products: int = 0
    affiliate_products_active: int = 0
    affiliate_clicks: int = 0
    affiliate_conversions: int = 0
    digital_products: int = 0
    digital_products_active: int = 0
    actual_revenue_net: Decimal = Decimal("0")
    actual_revenue_currency: str = "USD"
    actual_revenue_records: int = 0
    estimated_available: bool = False
    estimated_note: str = (
        "Estimated monetization figures are intentionally unavailable. "
        "No invented commissions, sales, or X monetization claims."
    )
    x_monetization_claim: str = (
        "X monetization availability is unverified — not claimed as available."
    )


class MonetizationAgentOutput(BaseModel):
    """Blueprint §3 Agent 5 output shape — offline / stub-safe."""

    affiliate_opportunities: list[dict[str, Any]] = Field(default_factory=list)
    digital_product_ideas: list[dict[str, Any]] = Field(default_factory=list)
    x_monetization_status: str = "unverified"
    actual_revenue: dict[str, Any] = Field(default_factory=dict)
    conversion_metrics: dict[str, Any] = Field(default_factory=dict)
    recommendations: list[str] = Field(default_factory=list)
    confidence: str = "low"
    eligibility: EligibilitySnapshot | None = None
    status: str = "ok"
    note: str = ""
