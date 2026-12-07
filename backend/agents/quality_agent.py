"""Quality & Compliance Agent — deterministic gates outside the LLM."""

from __future__ import annotations

from backend.agents.base import AgentContext, AgentResult, BaseAgent
from backend.config import Settings, get_settings
from backend.services.quality_gates import evaluate_quality_payload


class QualityAgent(BaseAgent):
    name = "quality"
    agent_type = "quality"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def run(self, context: AgentContext) -> AgentResult:
        # Rules-based only — LLM cannot override mandatory failures.
        gate = evaluate_quality_payload(context.payload or {}, settings=self.settings)
        return AgentResult(
            success=True,
            agent_name=self.name,
            data=gate.model_dump(),
        )
