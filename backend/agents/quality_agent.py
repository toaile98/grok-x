"""Quality & Compliance Agent stub — deterministic gates come later."""

from __future__ import annotations

from backend.agents.base import AgentContext, AgentResult, BaseAgent


class QualityAgent(BaseAgent):
    name = "quality"
    agent_type = "quality"

    async def run(self, context: AgentContext) -> AgentResult:
        # Phase 1: placeholder only. Real programmatic checks land in Phase 3.
        return AgentResult(
            success=True,
            agent_name=self.name,
            data={
                "passed": False,
                "score": 0,
                "checks": {"stub": True, "reason": "quality gates not implemented yet"},
                "status": "stub",
            },
        )
