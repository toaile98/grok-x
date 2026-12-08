"""Research item and Research Agent schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ResearchSource(BaseModel):
    url: str
    title: str = ""
    published_at: Optional[str] = None
    note: Optional[str] = None

    @field_validator("url")
    @classmethod
    def url_must_be_http(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("source URL must be http(s)")
        return value


class ResearchAgentOutput(BaseModel):
    """Structured Research Agent payload (blueprint §3)."""

    topic: str
    content_angle: str = ""
    audience: str = "AI practitioners and developers"
    why_it_matters: str = ""
    verified_facts: list[str] = Field(default_factory=list)
    sources: list[ResearchSource] = Field(default_factory=list)
    freshness: str = "unknown"
    commercial_opportunity: str = "none"
    risk_level: Literal["low", "medium", "high"] = "low"
    recommendation: Literal["create", "reject", "research_more"] = "research_more"
    summary: str = ""
    evidence: dict[str, Any] = Field(default_factory=dict)

    def has_evidence(self) -> bool:
        return bool(self.sources) and all(s.url for s in self.sources)


class ResearchRunRequest(BaseModel):
    topic: str = Field(..., min_length=2, max_length=512)
    language: Optional[str] = Field(
        default=None,
        description="Optional research/draft language (vi|en).",
    )
    persist: bool = True


class ResearchItemCreate(BaseModel):
    topic: str
    summary: Optional[str] = None
    sources: list[dict[str, Any]] = Field(default_factory=list)
    evidence: dict[str, Any] = Field(default_factory=dict)
    status: str = "new"
    agent_run_id: Optional[UUID] = None


class ResearchItemRead(BaseModel):
    id: UUID
    topic: str
    summary: Optional[str] = None
    sources: list[Any] = Field(default_factory=list)
    evidence: dict[str, Any] = Field(default_factory=dict)
    status: str
    agent_run_id: Optional[UUID] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
