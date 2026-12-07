"""Digital product catalog / briefs (offline-first; storefront sync stubbed)."""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import Settings, get_settings
from backend.models import DigitalProduct
from backend.schemas.monetization import DigitalProductCreate, DigitalProductUpdate
from backend.services.audit import write_audit_log
from backend.services.disclosure import normalize_eligibility, validate_http_url


def create_digital_product(
    session: Session,
    payload: DigitalProductCreate,
    *,
    actor: str = "system",
    settings: Settings | None = None,
) -> DigitalProduct:
    settings = settings or get_settings()
    url = (payload.url or "").strip()
    if url:
        ok, reason = validate_http_url(url)
        if not ok:
            raise HTTPException(status_code=400, detail=f"invalid product URL: {reason}")

    eligibility = normalize_eligibility(payload.eligibility_status, default="unverified")
    if eligibility == "eligible" and settings.monetization_eligibility_status != "eligible":
        eligibility = "unverified"

    storefront = (payload.storefront or settings.digital_storefront_name or "").strip()
    row = DigitalProduct(
        name=payload.name.strip(),
        description=payload.description,
        price_usd=payload.price_usd,
        currency=(payload.currency or "USD").strip().upper() or "USD",
        storefront=storefront,
        url=url,
        status=(payload.status or "draft").strip() or "draft",
        active=bool(payload.active),
        eligibility_status=eligibility,
        eligibility_region=(payload.eligibility_region or "VN").strip() or "VN",
        metadata_json=payload.metadata or {},
    )
    session.add(row)
    session.flush()
    write_audit_log(
        session,
        action="monetization.digital_product.create",
        actor=actor,
        entity_type="digital_products",
        entity_id=str(row.id),
        details={
            "name": row.name,
            "status": row.status,
            "eligibility_status": row.eligibility_status,
            "storefront_configured": settings.digital_storefront_configured(),
        },
    )
    return row


def update_digital_product(
    session: Session,
    product_id: UUID,
    payload: DigitalProductUpdate,
    *,
    actor: str = "system",
    settings: Settings | None = None,
) -> DigitalProduct:
    settings = settings or get_settings()
    row = session.get(DigitalProduct, product_id)
    if row is None:
        raise HTTPException(status_code=404, detail="digital product not found")

    data = payload.model_dump(exclude_unset=True)
    if "url" in data and data["url"] is not None:
        url = data["url"].strip()
        if url:
            ok, reason = validate_http_url(url)
            if not ok:
                raise HTTPException(status_code=400, detail=f"invalid product URL: {reason}")
        row.url = url
    if "name" in data and data["name"] is not None:
        row.name = data["name"].strip()
    if "description" in data:
        row.description = data["description"]
    if "price_usd" in data and data["price_usd"] is not None:
        row.price_usd = data["price_usd"]
    if "currency" in data and data["currency"] is not None:
        row.currency = data["currency"].strip().upper() or "USD"
    if "storefront" in data and data["storefront"] is not None:
        row.storefront = data["storefront"].strip()
    if "status" in data and data["status"] is not None:
        row.status = data["status"].strip() or "draft"
    if "active" in data and data["active"] is not None:
        row.active = bool(data["active"])
    if "eligibility_status" in data and data["eligibility_status"] is not None:
        eligibility = normalize_eligibility(data["eligibility_status"])
        if eligibility == "eligible" and settings.monetization_eligibility_status != "eligible":
            eligibility = "unverified"
        row.eligibility_status = eligibility
    if "eligibility_region" in data and data["eligibility_region"] is not None:
        row.eligibility_region = data["eligibility_region"].strip() or "VN"
    if "metadata" in data and data["metadata"] is not None:
        row.metadata_json = data["metadata"]

    session.add(row)
    session.flush()
    write_audit_log(
        session,
        action="monetization.digital_product.update",
        actor=actor,
        entity_type="digital_products",
        entity_id=str(row.id),
        details={"fields": sorted(data.keys()), "eligibility_status": row.eligibility_status},
    )
    return row


def list_digital_products(
    session: Session,
    *,
    active_only: bool = False,
    limit: int = 100,
) -> list[DigitalProduct]:
    stmt = select(DigitalProduct).order_by(DigitalProduct.created_at.desc()).limit(limit)
    if active_only:
        stmt = stmt.where(DigitalProduct.active.is_(True))
    return list(session.scalars(stmt))


def get_digital_product(session: Session, product_id: UUID) -> DigitalProduct:
    row = session.get(DigitalProduct, product_id)
    if row is None:
        raise HTTPException(status_code=404, detail="digital product not found")
    return row


def count_digital_stats(session: Session) -> dict[str, int]:
    products = int(session.scalar(select(func.count()).select_from(DigitalProduct)) or 0)
    active = int(
        session.scalar(
            select(func.count())
            .select_from(DigitalProduct)
            .where(DigitalProduct.active.is_(True))
        )
        or 0
    )
    return {
        "digital_products": products,
        "digital_products_active": active,
    }
