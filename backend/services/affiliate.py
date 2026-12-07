"""Affiliate product catalog + click tracking (offline-first)."""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import Settings, get_settings
from backend.models import AffiliateClick, AffiliateProduct
from backend.schemas.monetization import (
    AffiliateClickCreate,
    AffiliateProductCreate,
    AffiliateProductUpdate,
)
from backend.services.audit import write_audit_log
from backend.services.disclosure import normalize_eligibility, validate_http_url


def create_affiliate_product(
    session: Session,
    payload: AffiliateProductCreate,
    *,
    actor: str = "system",
    settings: Settings | None = None,
) -> AffiliateProduct:
    settings = settings or get_settings()
    ok, reason = validate_http_url(payload.url)
    if not ok:
        raise HTTPException(status_code=400, detail=f"invalid affiliate URL: {reason}")

    # New products default to unverified for VN — never auto-mark eligible.
    eligibility = normalize_eligibility(payload.eligibility_status, default="unverified")
    if eligibility == "eligible" and settings.monetization_eligibility_status != "eligible":
        # Refuse to claim eligibility until global/user confirmation.
        eligibility = "unverified"

    row = AffiliateProduct(
        name=payload.name.strip(),
        url=payload.url.strip(),
        network=payload.network.strip(),
        active=bool(payload.active) and settings.affiliate_enabled,
        eligibility_status=eligibility,
        eligibility_region=(payload.eligibility_region or "VN").strip() or "VN",
        disclosure_required=payload.disclosure_required,
        disclosure_template=payload.disclosure_template,
        commission_terms_note=payload.commission_terms_note,
        tracking_code=payload.tracking_code,
        notes=payload.notes,
        metadata_json=payload.metadata or {},
    )
    session.add(row)
    session.flush()
    write_audit_log(
        session,
        action="monetization.affiliate_product.create",
        actor=actor,
        entity_type="affiliate_products",
        entity_id=str(row.id),
        details={
            "name": row.name,
            "active": row.active,
            "eligibility_status": row.eligibility_status,
            "affiliate_enabled": settings.affiliate_enabled,
        },
    )
    return row


def update_affiliate_product(
    session: Session,
    product_id: UUID,
    payload: AffiliateProductUpdate,
    *,
    actor: str = "system",
    settings: Settings | None = None,
) -> AffiliateProduct:
    settings = settings or get_settings()
    row = session.get(AffiliateProduct, product_id)
    if row is None:
        raise HTTPException(status_code=404, detail="affiliate product not found")

    data = payload.model_dump(exclude_unset=True)
    if "url" in data and data["url"] is not None:
        ok, reason = validate_http_url(data["url"])
        if not ok:
            raise HTTPException(status_code=400, detail=f"invalid affiliate URL: {reason}")
        row.url = data["url"].strip()
    if "name" in data and data["name"] is not None:
        row.name = data["name"].strip()
    if "network" in data and data["network"] is not None:
        row.network = data["network"].strip()
    if "active" in data and data["active"] is not None:
        # Products cannot go live while AFFILIATE_ENABLED is false.
        row.active = bool(data["active"]) and settings.affiliate_enabled
    if "eligibility_status" in data and data["eligibility_status"] is not None:
        eligibility = normalize_eligibility(data["eligibility_status"])
        if eligibility == "eligible" and settings.monetization_eligibility_status != "eligible":
            eligibility = "unverified"
        row.eligibility_status = eligibility
    if "eligibility_region" in data and data["eligibility_region"] is not None:
        row.eligibility_region = data["eligibility_region"].strip() or "VN"
    if "disclosure_required" in data and data["disclosure_required"] is not None:
        row.disclosure_required = bool(data["disclosure_required"])
    if "disclosure_template" in data and data["disclosure_template"] is not None:
        row.disclosure_template = data["disclosure_template"]
    if "commission_terms_note" in data:
        row.commission_terms_note = data["commission_terms_note"]
    if "tracking_code" in data:
        row.tracking_code = data["tracking_code"]
    if "notes" in data:
        row.notes = data["notes"]
    if "metadata" in data and data["metadata"] is not None:
        row.metadata_json = data["metadata"]

    session.add(row)
    session.flush()
    write_audit_log(
        session,
        action="monetization.affiliate_product.update",
        actor=actor,
        entity_type="affiliate_products",
        entity_id=str(row.id),
        details={"fields": sorted(data.keys()), "eligibility_status": row.eligibility_status},
    )
    return row


def list_affiliate_products(
    session: Session,
    *,
    active_only: bool = False,
    limit: int = 100,
) -> list[AffiliateProduct]:
    stmt = select(AffiliateProduct).order_by(AffiliateProduct.created_at.desc()).limit(limit)
    if active_only:
        stmt = stmt.where(AffiliateProduct.active.is_(True))
    return list(session.scalars(stmt))


def get_affiliate_product(session: Session, product_id: UUID) -> AffiliateProduct:
    row = session.get(AffiliateProduct, product_id)
    if row is None:
        raise HTTPException(status_code=404, detail="affiliate product not found")
    return row


def record_affiliate_click(
    session: Session,
    payload: AffiliateClickCreate,
    *,
    actor: str = "system",
) -> AffiliateClick:
    product = session.get(AffiliateProduct, payload.affiliate_product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="affiliate product not found")
    row = AffiliateClick(
        affiliate_product_id=payload.affiliate_product_id,
        content_draft_id=payload.content_draft_id,
        referrer=payload.referrer,
        converted=bool(payload.converted),
    )
    session.add(row)
    session.flush()
    write_audit_log(
        session,
        action="monetization.affiliate_click",
        actor=actor,
        entity_type="affiliate_clicks",
        entity_id=str(row.id),
        details={
            "affiliate_product_id": str(payload.affiliate_product_id),
            "converted": row.converted,
            "note": "Click recorded; conversions require verified network data — never invent.",
        },
    )
    return row


def list_affiliate_clicks(session: Session, *, limit: int = 100) -> list[AffiliateClick]:
    stmt = select(AffiliateClick).order_by(AffiliateClick.clicked_at.desc()).limit(limit)
    return list(session.scalars(stmt))


def count_affiliate_stats(session: Session) -> dict[str, int]:
    products = int(session.scalar(select(func.count()).select_from(AffiliateProduct)) or 0)
    active = int(
        session.scalar(
            select(func.count())
            .select_from(AffiliateProduct)
            .where(AffiliateProduct.active.is_(True))
        )
        or 0
    )
    clicks = int(session.scalar(select(func.count()).select_from(AffiliateClick)) or 0)
    conversions = int(
        session.scalar(
            select(func.count())
            .select_from(AffiliateClick)
            .where(AffiliateClick.converted.is_(True))
        )
        or 0
    )
    return {
        "affiliate_products": products,
        "affiliate_products_active": active,
        "affiliate_clicks": clicks,
        "affiliate_conversions": conversions,
    }


def matching_affiliate_urls(session: Session, urls: list[str]) -> list[AffiliateProduct]:
    """Return catalog products whose URL appears in the given URL list."""
    if not urls:
        return []
    normalized = {u.strip().rstrip("/") for u in urls if u and u.strip()}
    if not normalized:
        return []
    rows = list(session.scalars(select(AffiliateProduct)))
    matches: list[AffiliateProduct] = []
    for row in rows:
        candidate = (row.url or "").strip().rstrip("/")
        if candidate and candidate in normalized:
            matches.append(row)
    return matches
