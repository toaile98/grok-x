"""Monetization orchestration — eligibility, revenue, agent-facing summary."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from backend.config import Settings, get_settings
from backend.integrations.affiliate_client import REQUIRED_LIVE_ENV_VARS, AffiliateClient
from backend.models import RevenueRecord
from backend.schemas.monetization import (
    EligibilitySnapshot,
    MonetizationAgentOutput,
    MonetizationSummary,
    RevenueRecordCreate,
)
from backend.services import affiliate as affiliate_service
from backend.services import digital_products as digital_service
from backend.services.analytics import list_revenue_records
from backend.services.audit import write_audit_log
from backend.services.disclosure import normalize_eligibility


def build_eligibility_snapshot(
    settings: Settings | None = None,
) -> EligibilitySnapshot:
    settings = settings or get_settings()
    status = normalize_eligibility(
        settings.monetization_eligibility_status, default="unverified"
    )
    x_status = normalize_eligibility(
        settings.x_monetization_eligibility, default="unverified"
    )
    client = AffiliateClient(settings=settings)
    missing = list(client.missing_credentials)
    if not settings.digital_storefront_configured():
        for key in (
            "DIGITAL_STOREFRONT_NAME",
            "DIGITAL_STOREFRONT_API_KEY",
            "DIGITAL_STOREFRONT_API_BASE_URL",
        ):
            if key not in missing:
                # Only list storefront keys that are actually empty.
                if key == "DIGITAL_STOREFRONT_API_KEY" and not settings.digital_storefront_api_key:
                    missing.append(key)
                elif key == "DIGITAL_STOREFRONT_NAME" and not settings.digital_storefront_name:
                    missing.append(key)
                elif (
                    key == "DIGITAL_STOREFRONT_API_BASE_URL"
                    and not settings.digital_storefront_api_base_url
                ):
                    missing.append(key)

    return EligibilitySnapshot(
        status=status,  # type: ignore[arg-type]
        region=settings.monetization_eligibility_region or "VN",
        x_monetization=x_status,  # type: ignore[arg-type]
        affiliate_programs=status,  # type: ignore[arg-type]
        digital_storefront=status,  # type: ignore[arg-type]
        affiliate_enabled=settings.affiliate_enabled,
        affiliate_network_configured=settings.affiliate_network_configured(),
        digital_storefront_configured=settings.digital_storefront_configured(),
        required_env_vars=sorted(set(list(REQUIRED_LIVE_ENV_VARS) + missing)),
    )


def build_monetization_summary(
    session: Session,
    settings: Settings | None = None,
) -> MonetizationSummary:
    settings = settings or get_settings()
    eligibility = build_eligibility_snapshot(settings)
    aff = affiliate_service.count_affiliate_stats(session)
    dig = digital_service.count_digital_stats(session)
    revenue_rows = list_revenue_records(session, actual_only=True, limit=10_000)
    net = sum((r.net_amount for r in revenue_rows), Decimal("0"))
    currency = revenue_rows[0].currency if revenue_rows else "USD"
    return MonetizationSummary(
        eligibility=eligibility,
        affiliate_products=aff["affiliate_products"],
        affiliate_products_active=aff["affiliate_products_active"],
        affiliate_clicks=aff["affiliate_clicks"],
        affiliate_conversions=aff["affiliate_conversions"],
        digital_products=dig["digital_products"],
        digital_products_active=dig["digital_products_active"],
        actual_revenue_net=net,
        actual_revenue_currency=currency,
        actual_revenue_records=len(revenue_rows),
        estimated_available=False,
    )


def create_revenue_record(
    session: Session,
    payload: RevenueRecordCreate,
    *,
    actor: str = "system",
) -> RevenueRecord:
    """Persist revenue with validated gross/fees/refunds/net. Never invent amounts."""
    row = RevenueRecord(
        source=payload.source.strip(),
        gross_amount=payload.gross_amount,
        fees=payload.fees,
        refunds=payload.refunds,
        net_amount=payload.net_amount if payload.net_amount is not None else (
            payload.gross_amount - payload.fees - payload.refunds
        ),
        currency=(payload.currency or "USD").strip().upper() or "USD",
        is_actual=bool(payload.is_actual),
    )
    if payload.recorded_at is not None:
        row.recorded_at = payload.recorded_at
    session.add(row)
    session.flush()
    write_audit_log(
        session,
        action="monetization.revenue.create",
        actor=actor,
        entity_type="revenue_records",
        entity_id=str(row.id),
        details={
            "source": row.source,
            "gross_amount": str(row.gross_amount),
            "fees": str(row.fees),
            "refunds": str(row.refunds),
            "net_amount": str(row.net_amount),
            "is_actual": row.is_actual,
        },
    )
    return row


def build_agent_output(
    session: Session,
    settings: Settings | None = None,
) -> MonetizationAgentOutput:
    settings = settings or get_settings()
    summary = build_monetization_summary(session, settings)
    eligibility = summary.eligibility
    client = AffiliateClient(settings=settings)
    lookup = client.list_programs()

    products = affiliate_service.list_affiliate_products(session, limit=20)
    opportunities = [
        {
            "id": str(p.id),
            "name": p.name,
            "network": p.network,
            "eligibility_status": p.eligibility_status,
            "active": p.active,
            "commission_terms_note": p.commission_terms_note,
            # Never invent rates — only echo stored notes.
            "commission_rate": None,
        }
        for p in products
    ]

    digitals = digital_service.list_digital_products(session, limit=20)
    ideas = [
        {
            "id": str(d.id),
            "name": d.name,
            "status": d.status,
            "price_usd": str(d.price_usd),
            "eligibility_status": d.eligibility_status,
            "storefront": d.storefront,
        }
        for d in digitals
    ]

    recommendations: list[str] = [
        "Keep AFFILIATE_ENABLED=false until VN eligibility is user-confirmed.",
        "Require clear affiliate disclosure on every promotional draft.",
        "Do not claim X creator monetization is available without official confirmation.",
    ]
    if lookup.stub:
        recommendations.append(
            "Affiliate network credentials missing — local catalog stubs only "
            f"(set {', '.join(REQUIRED_LIVE_ENV_VARS)} for live sync)."
        )

    actual_revenue = {
        "net_amount": str(summary.actual_revenue_net),
        "currency": summary.actual_revenue_currency,
        "record_count": summary.actual_revenue_records,
        "is_actual": True,
    }
    conversion_metrics = {
        "clicks": summary.affiliate_clicks,
        "conversions": summary.affiliate_conversions,
        "note": "Conversions only from recorded clicks; never invent rates.",
    }

    return MonetizationAgentOutput(
        affiliate_opportunities=opportunities,
        digital_product_ideas=ideas,
        x_monetization_status=eligibility.x_monetization,
        actual_revenue=actual_revenue,
        conversion_metrics=conversion_metrics,
        recommendations=recommendations,
        confidence="low" if eligibility.status in {"unverified", "unknown"} else "medium",
        eligibility=eligibility,
        status="stub" if lookup.stub else "ok",
        note=(
            "Phase 6 offline monetization modules. "
            f"Region={eligibility.region} eligibility={eligibility.status}. "
            + lookup.note
        ),
    )
