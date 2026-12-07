"""Celery application stub — no publish tasks registered in Phase 1."""

from celery import Celery

from backend.config import get_settings

settings = get_settings()

celery_app = Celery(
    "grok_x",
    broker=settings.redis_url,
    backend=settings.redis_url,
)
celery_app.conf.update(
    task_always_eager=False,
    task_ignore_result=True,
    timezone="UTC",
    enable_utc=True,
)


@celery_app.task(name="grok_x.heartbeat")
def heartbeat() -> dict[str, str]:
    """Simple worker liveness task."""
    return {"status": "ok", "worker": "stub"}
