"""Quality gate schemas (deterministic checks + agent decision)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

QualityDecision = Literal["APPROVED", "REJECTED", "NEEDS_REVIEW"]


class GateCheckResult(BaseModel):
    """One deterministic rule result."""

    name: str
    passed: bool
    mandatory: bool = True
    detail: str = ""
    weight: int = 0  # points deducted when failed (soft) or noted


class QualityGateResult(BaseModel):
    """Aggregate deterministic quality evaluation."""

    decision: QualityDecision
    passed: bool
    score: int
    score_min: int
    checks: list[GateCheckResult] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    required_changes: list[str] = Field(default_factory=list)
    compliance_passed: bool = False

    def checks_map(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "compliance_passed": self.compliance_passed,
            "score_min": self.score_min,
            "items": [c.model_dump() for c in self.checks],
            "issues": self.issues,
            "required_changes": self.required_changes,
            "deterministic": True,
        }


class QualityCheckRead(BaseModel):
    id: UUID
    content_draft_id: UUID
    passed: bool
    score: int
    decision: str
    checks: dict[str, Any] = Field(default_factory=dict)
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class QualityRunRequest(BaseModel):
    """Optional overrides when evaluating a draft."""

    persist: bool = True
    actor: str = "system"
