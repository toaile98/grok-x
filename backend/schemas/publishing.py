"""Publishing / controlled test-publish schemas."""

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
