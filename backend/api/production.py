"""Production readiness / blocker checklist APIs (blueprint §14)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.schemas.production import ProductionBlockersResponse, ProductionReadiness
from backend.services.production_gates import evaluate_production_readiness, list_blockers

router = APIRouter(prefix="/api/production", tags=["production"])


@router.get("/readiness", response_model=ProductionReadiness)
def production_readiness(db: Session = Depends(get_db)) -> ProductionReadiness:
    """
    Offline-safe production readiness snapshot.

    Does not call X or xAI. Reports which gates pass locally and what
    remains blocked on credentials / eligibility / explicit enable.
    """
    return evaluate_production_readiness(db)


@router.get("/blockers", response_model=ProductionBlockersResponse)
def production_blockers(db: Session = Depends(get_db)) -> ProductionBlockersResponse:
    """Checklist of remaining human/credential blockers before autonomous publish."""
    return list_blockers(db)
