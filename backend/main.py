"""FastAPI application entrypoint for grok-x."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api.agents import router as agents_router
from backend.api.analytics import router as analytics_router
from backend.api.content import router as content_router
from backend.api.dashboard import router as dashboard_router
from backend.api.health import router as health_router
from backend.api.monetization import router as monetization_router
from backend.api.pipeline import router as pipeline_router
from backend.api.production import router as production_router
from backend.api.publishing import router as publishing_router
from backend.api.quality import router as quality_router
from backend.api.research import router as research_router
from backend.config import get_settings

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.7.0",
        description=(
            "Autonomous X account AI — Phase 7 production gates / offline E2E. "
            "Publish disabled by default (AUTO_PUBLISH_ENABLED=false). "
            "Offline pipeline complete; live X/xAI remain credential-blocked."
        ),
    )
    app.include_router(health_router)
    app.include_router(research_router)
    app.include_router(content_router)
    app.include_router(pipeline_router)
    app.include_router(quality_router)
    app.include_router(publishing_router)
    app.include_router(dashboard_router)
    app.include_router(agents_router)
    app.include_router(analytics_router)
    app.include_router(monetization_router)
    app.include_router(production_router)

    if FRONTEND_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

        @app.get("/", include_in_schema=False)
        def dashboard_index() -> FileResponse:
            return FileResponse(FRONTEND_DIR / "index.html")

        @app.get("/dashboard", include_in_schema=False)
        def dashboard_alias() -> FileResponse:
            return FileResponse(FRONTEND_DIR / "index.html")

    return app


app = create_app()
