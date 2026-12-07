"""Content draft schemas and duplicate-check results."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class ContentAgentOutput(BaseModel):
    """Structured Content Creator Agent payload (blueprint §3)."""

    post_type: str = "short_post"
    headline: str = ""
    posts: list[str] = Field(default_factory=list)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    affiliate_candidate: bool = False
    affiliate_disclosure: str = ""
    visual_brief: str = ""
    call_to_action: str = ""
    format: str = "tweet"
    language: str = "en"
    body: str = ""

    def composed_body(self) -> str:
        if self.body.strip():
            return self.body.strip()
        if not self.posts:
            return self.headline.strip()
        if len(self.posts) == 1:
            return self.posts[0].strip()
        return "\n\n".join(f"{i + 1}/{len(self.posts)} {p.strip()}" for i, p in enumerate(self.posts))


class ContentDraftCreate(BaseModel):
    research_item_id: Optional[UUID] = None
    content_key: Optional[str] = None
    format: str = "tweet"
    body: str = Field(..., min_length=1)
    language: str = "en"
    metadata: dict[str, Any] = Field(default_factory=dict)
    force: bool = False  # allow save even if duplicate detected


class ContentDraftVersionCreate(BaseModel):
    body: str = Field(..., min_length=1)
    format: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    force: bool = False


class DuplicateCheckResult(BaseModel):
    is_duplicate: bool
    match_type: Optional[str] = None  # exact_hash | similar
    similarity: Optional[float] = None
    matched_draft_id: Optional[UUID] = None
    matched_content_key: Optional[str] = None
    matched_version: Optional[int] = None
    body_hash: str


class ContentDraftRead(BaseModel):
    id: UUID
    content_key: str
    version: int
    format: str
    body: str
    language: str
    status: str
    research_item_id: Optional[UUID] = None
    body_hash: Optional[str] = None
    is_duplicate: bool = False
    metadata_json: dict[str, Any] = Field(default_factory=dict, validation_alias="metadata_json")
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True, "populate_by_name": True}
