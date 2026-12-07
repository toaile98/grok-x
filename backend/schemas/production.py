"""Production readiness / release-gate schemas (blueprint §14)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


GateStatus = Literal["pass", "fail", "blocked", "pending", "n/a"]


class GateItem(BaseModel):
    """One production release gate or acceptance criterion."""

    id: str
    name: str
    status: GateStatus
    offline_verifiable: bool = True
    detail: str = ""
    blocker: bool = False
    required_for_auto_publish: bool = True


class BlockerItem(BaseModel):
    """Human action or credential still blocking full production."""

    id: str
    category: Literal[
        "credentials",
        "eligibility",
        "explicit_enable",
        "ops",
        "verification",
    ]
    title: str
    detail: str
    env_vars: list[str] = Field(default_factory=list)
    required_for_auto_publish: bool = True


class ProductionReadiness(BaseModel):
    """Aggregated production readiness snapshot (offline-safe)."""

    phase: str = "P7"
    offline_pipeline_complete: bool
    auto_publish_enabled: bool
    autonomous_publish_ready: bool
    critical_offline_gates_passed: bool
    gates: list[GateItem]
    blockers: list[BlockerItem]
    budget: dict[str, Any] = Field(default_factory=dict)
    safety: dict[str, Any] = Field(default_factory=dict)
    credentials: dict[str, Any] = Field(default_factory=dict)
    checklist_summary: str = ""
    notes: list[str] = Field(default_factory=list)


class ProductionBlockersResponse(BaseModel):
    blockers: list[BlockerItem]
    auto_publish_enabled: bool = False
    offline_pipeline_complete: bool = False
    next_human_steps: list[str] = Field(default_factory=list)
