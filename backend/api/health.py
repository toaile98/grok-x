"""Minimal health / readiness endpoints."""

from fastapi import APIRouter

from backend.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    """Liveness probe — does not call external APIs."""
    settings = get_settings()
    return {
        "status": "ok",
        "app": settings.app_name,
        "env": settings.app_env,
        "auto_publish_enabled": settings.auto_publish_enabled,
        "kill_switch": settings.kill_switch,
        "publishing_allowed": settings.publishing_allowed(),
    }
