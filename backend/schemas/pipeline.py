"""Research → draft pipeline request/response schemas."""

from __future__ import annotations

from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from backend.schemas.content import ContentDraftRead, DuplicateCheckResult
from backend.schemas.research import ResearchItemRead


class PipelineRequest(BaseModel):
    topic: str = Field(..., min_length=2, max_length=512)
    language: str | None = Field(
        default=None,
        description="Optional draft language (vi|en). Defaults from topic config or en.",
    )
    persist: bool = True
    force_duplicate: bool = False


class PipelineResult(BaseModel):
    topic: str
    research_item: Optional[ResearchItemRead] = None
    content_draft: Optional[ContentDraftRead] = None
    duplicate: Optional[DuplicateCheckResult] = None
    research_run_id: Optional[UUID] = None
    content_run_id: Optional[UUID] = None
    recommendation: Optional[str] = None
    halted: bool = False
    halt_reason: Optional[str] = None
    auto_publish_enabled: bool = False
    details: dict[str, Any] = Field(default_factory=dict)
