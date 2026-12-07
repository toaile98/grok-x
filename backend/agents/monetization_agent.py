"""Monetization & Analytics Agent stub — deferred until content pipeline is solid."""

from __future__ import annotations

from backend.agents.base import AgentContext, AgentResult, BaseAgent
from backend.config import get_settings


class MonetizationAgent(BaseAgent):
    name = "monetization"
    agent_type = "monetization"

    async def run(self, context: AgentContext) -> AgentResult:
        settings = get_settings()
        return AgentResult(
            success=True,
            agent_name=self.name,
            data={
                "affiliate_enabled": settings.affiliate_enabled,
                "recommendations": [],
                "status": "stub",
                "note": "Monetization logic deferred; tables exist as stubs only",
            },
        )
