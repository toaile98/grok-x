"""Publishing / queue / controlled test-publish schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class TestPublishRequest(BaseModel):
    """Explicit controlled test publish of an approved draft."""

    content_draft_id: UUID
    actor: str = "system"
    # Dry-run never hits X even if flags+credentials allow.
    dry_run: bool = False


class PublishAttemptResult(BaseModel):
    published: bool
    refused: bool = False
    reason: str = ""
    status: str = "refused"
    dry_run: bool = False
    x_post_id: Optional[str] = None
    queue_item_id: Optional[UUID] = None
    published_post_id: Optional[UUID] = None
    auto_publish_enabled: bool = False
    kill_switch: bool = False
    credentials_configured: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class EnqueueRequest(BaseModel):
    content_draft_id: UUID
    scheduled_at: Optional[datetime] = None
    actor: str = "system"


class QueueItemRead(BaseModel):
    id: UUID
    content_draft_id: UUID
    status: str
    scheduled_at: Optional[datetime] = None
    idempotency_key: str
    attempts: int
    last_error: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class EnqueueResult(BaseModel):
    created: bool
    item: QueueItemRead


class ProcessQueueRequest(BaseModel):
    actor: str = "system"
    dry_run: bool = False


class SchedulerTickRequest(BaseModel):
    actor: str = "api"
    limit: int = Field(default=20, ge=1, le=100)
    # When false, evaluate due items without Celery dispatch (safe local tick).
    dispatch: bool = False


class SchedulerTickResult(BaseModel):
    tick_at: str
    allowed: bool
    reason: str
    due_count: int
    dispatched: list[str] = Field(default_factory=list)
    skipped: list[dict[str, Any]] = Field(default_factory=list)
    safety: dict[str, Any] = Field(default_factory=dict)
    kill_switch_active: bool = False


class KillSwitchRequest(BaseModel):
    enabled: bool
    actor: str = "system"
    # When enabling, optionally pause queued/scheduled rows (never delete).
    pause_queued: bool = True


class SafetyStatus(BaseModel):
    auto_publish_enabled: bool
    kill_switch_env: bool
    kill_switch_active: bool
    publishing_jobs_allowed: bool
    affiliate_enabled: bool
    daily_post_limit: int
    x_credentials_configured: bool
    monetization_eligibility_status: str = "unverified"
    monetization_eligibility_region: str = "VN"
    x_monetization_eligibility: str = "unverified"
    affiliate_network_configured: bool = False
    digital_storefront_configured: bool = False
    ai_budget_exceeded: bool = False
    ai_work_allowed: bool = True


class AuditLogRead(BaseModel):
    id: UUID
    actor: str
    action: str
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ManualPublishRequest(BaseModel):
    """Mark a draft/queue item as already posted — local-first, no X API."""

    content_draft_id: Optional[UUID] = None
    queue_item_id: Optional[UUID] = None
    posted_url: Optional[str] = Field(default=None, max_length=2048)
    posted_at: Optional[datetime] = None
    note: Optional[str] = Field(default=None, max_length=2000)
    actor: str = "dashboard"


class ManualPublishResult(BaseModel):
    published: bool
    already_published: bool = False
    source: str = "manual"
    status: str = "published"
    reason: str = ""
    content_draft_id: Optional[UUID] = None
    queue_item_id: Optional[UUID] = None
    published_post_id: Optional[UUID] = None
    x_post_id: Optional[str] = None
    posted_url: Optional[str] = None
    published_at: Optional[datetime] = None
    note: Optional[str] = None
    auto_publish_enabled: bool = False
    x_api_called: bool = False
    details: dict[str, Any] = Field(default_factory=dict)
