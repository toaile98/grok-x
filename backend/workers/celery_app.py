"""Celery application — Redis broker, queue tasks, beat schedule."""

from celery import Celery
from celery.schedules import crontab

from backend.config import get_settings

settings = get_settings()

# Local default 15m; clamp so misconfigured env cannot thrash the worker.
_draft_interval = float(max(60, int(settings.draft_schedule_interval_seconds or 900)))

celery_app = Celery(
    "grok_x",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["backend.workers.tasks"],
)
celery_app.conf.update(
    task_always_eager=False,
    task_ignore_result=False,
    timezone="UTC",
    enable_utc=True,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    # Beat: publish queue tick + offline research→draft (UTC).
    beat_schedule={
        "publishing-queue-tick": {
            "task": "grok_x.scheduler_tick",
            "schedule": 60.0,
            "args": (),
            "kwargs": {"limit": 20, "dispatch": True},
        },
        "research-to-draft-tick": {
            "task": "grok_x.research_to_draft_tick",
            "schedule": _draft_interval,
            "args": (),
            "kwargs": {},
        },
    },
)


@celery_app.task(name="grok_x.heartbeat")
def heartbeat() -> dict[str, str]:
    """Simple worker liveness task."""
    return {"status": "ok", "worker": "celery"}


# Keep crontab import referenced so deployments can extend beat schedules.
_ = crontab
