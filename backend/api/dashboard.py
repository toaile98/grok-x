"""Dashboard overview and settings APIs."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.schemas.dashboard import DashboardOverview, DashboardSettings
from backend.services import dashboard as dashboard_service

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/overview", response_model=DashboardOverview)
def overview(db: Session = Depends(get_db)) -> DashboardOverview:
    """Operational overview: agents, drafts, queue, posts, safety flags."""
    return dashboard_service.build_overview(db)


@router.get("/settings", response_model=DashboardSettings)
def settings(db: Session = Depends(get_db)) -> DashboardSettings:
    """Feature flags, limits, and credential configuration status."""
    return dashboard_service.build_settings(db)
