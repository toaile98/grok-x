"""FastAPI application entrypoint for grok-x."""

from fastapi import FastAPI

from backend.api.content import router as content_router
from backend.api.health import router as health_router
from backend.api.pipeline import router as pipeline_router
from backend.api.publishing import router as publishing_router
from backend.api.quality import router as quality_router
from backend.api.research import router as research_router
from backend.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.3.0",
        description=(
            "Autonomous X account AI — Phase 3 quality gates + controlled X client. "
            "Publish disabled by default (AUTO_PUBLISH_ENABLED=false)."
        ),
    )
    app.include_router(health_router)
    app.include_router(research_router)
    app.include_router(content_router)
    app.include_router(pipeline_router)
    app.include_router(quality_router)
    app.include_router(publishing_router)
    return app


app = create_app()
