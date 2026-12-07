"""Monetization APIs — affiliate, digital products, eligibility, revenue."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.agents.base import AgentContext
from backend.agents.monetization_agent import MonetizationAgent
from backend.db import get_db
from backend.schemas.monetization import (
    AffiliateClickCreate,
    AffiliateClickRead,
    AffiliateProductCreate,
    AffiliateProductRead,
    AffiliateProductUpdate,
    DigitalProductCreate,
    DigitalProductRead,
    DigitalProductUpdate,
    EligibilitySnapshot,
    MonetizationAgentOutput,
    MonetizationSummary,
    RevenueRecordCreate,
)
from backend.schemas.analytics import RevenueRecordRead
from backend.services import affiliate as affiliate_service
from backend.services import digital_products as digital_service
from backend.services import monetization as monetization_service
from backend.services.analytics import to_revenue_record_read

router = APIRouter(prefix="/api/monetization", tags=["monetization"])


@router.get("/eligibility", response_model=EligibilitySnapshot)
def eligibility() -> EligibilitySnapshot:
    """VN eligibility stays unverified/unknown until the user confirms."""
    return monetization_service.build_eligibility_snapshot()


@router.get("/summary", response_model=MonetizationSummary)
def summary(db: Session = Depends(get_db)) -> MonetizationSummary:
    return monetization_service.build_monetization_summary(db)


@router.post("/agent/run", response_model=MonetizationAgentOutput)
async def run_monetization_agent(db: Session = Depends(get_db)) -> MonetizationAgentOutput:
    agent = MonetizationAgent()
    result = await agent.run(AgentContext(payload={"_session": db}))
    return MonetizationAgentOutput.model_validate(result.data)


@router.get("/affiliate/products", response_model=list[AffiliateProductRead])
def list_affiliate_products(
    active_only: bool = False,
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[AffiliateProductRead]:
    rows = affiliate_service.list_affiliate_products(db, active_only=active_only, limit=limit)
    return [AffiliateProductRead.model_validate(r) for r in rows]


@router.post("/affiliate/products", response_model=AffiliateProductRead)
def create_affiliate_product(
    payload: AffiliateProductCreate,
    db: Session = Depends(get_db),
) -> AffiliateProductRead:
    row = affiliate_service.create_affiliate_product(db, payload, actor="api")
    return AffiliateProductRead.model_validate(row)


@router.get("/affiliate/products/{product_id}", response_model=AffiliateProductRead)
def get_affiliate_product(product_id: UUID, db: Session = Depends(get_db)) -> AffiliateProductRead:
    row = affiliate_service.get_affiliate_product(db, product_id)
    return AffiliateProductRead.model_validate(row)


@router.patch("/affiliate/products/{product_id}", response_model=AffiliateProductRead)
def update_affiliate_product(
    product_id: UUID,
    payload: AffiliateProductUpdate,
    db: Session = Depends(get_db),
) -> AffiliateProductRead:
    row = affiliate_service.update_affiliate_product(db, product_id, payload, actor="api")
    return AffiliateProductRead.model_validate(row)


@router.get("/affiliate/clicks", response_model=list[AffiliateClickRead])
def list_affiliate_clicks(
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[AffiliateClickRead]:
    rows = affiliate_service.list_affiliate_clicks(db, limit=limit)
    return [AffiliateClickRead.model_validate(r) for r in rows]


@router.post("/affiliate/clicks", response_model=AffiliateClickRead)
def record_affiliate_click(
    payload: AffiliateClickCreate,
    db: Session = Depends(get_db),
) -> AffiliateClickRead:
    row = affiliate_service.record_affiliate_click(db, payload, actor="api")
    return AffiliateClickRead.model_validate(row)


@router.get("/digital-products", response_model=list[DigitalProductRead])
def list_digital_products(
    active_only: bool = False,
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[DigitalProductRead]:
    rows = digital_service.list_digital_products(db, active_only=active_only, limit=limit)
    return [DigitalProductRead.model_validate(r) for r in rows]


@router.post("/digital-products", response_model=DigitalProductRead)
def create_digital_product(
    payload: DigitalProductCreate,
    db: Session = Depends(get_db),
) -> DigitalProductRead:
    row = digital_service.create_digital_product(db, payload, actor="api")
    return DigitalProductRead.model_validate(row)


@router.get("/digital-products/{product_id}", response_model=DigitalProductRead)
def get_digital_product(product_id: UUID, db: Session = Depends(get_db)) -> DigitalProductRead:
    row = digital_service.get_digital_product(db, product_id)
    return DigitalProductRead.model_validate(row)


@router.patch("/digital-products/{product_id}", response_model=DigitalProductRead)
def update_digital_product(
    product_id: UUID,
    payload: DigitalProductUpdate,
    db: Session = Depends(get_db),
) -> DigitalProductRead:
    row = digital_service.update_digital_product(db, product_id, payload, actor="api")
    return DigitalProductRead.model_validate(row)


@router.post("/revenue", response_model=RevenueRecordRead)
def create_revenue(
    payload: RevenueRecordCreate,
    db: Session = Depends(get_db),
) -> RevenueRecordRead:
    """Record actual revenue with gross/fees/refunds/net validation."""
    row = monetization_service.create_revenue_record(db, payload, actor="api")
    return to_revenue_record_read(row)
