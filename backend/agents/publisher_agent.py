"""Publisher & Growth Agent stub — NO live X publishing in Phase 1."""

from __future__ import annotations

from backend.agents.base import AgentContext, AgentResult, BaseAgent
from backend.config import get_settings


class PublisherAgent(BaseAgent):
    name = "publisher"
    agent_type = "publisher"

    async def run(self, context: AgentContext) -> AgentResult:
        settings = get_settings()
        if not settings.publishing_allowed():
            return AgentResult(
                success=True,
                agent_name=self.name,
                data={
                    "published": False,
                    "reason": "publishing disabled (AUTO_PUBLISH_ENABLED=false or KILL_SWITCH)",
                    "auto_publish_enabled": settings.auto_publish_enabled,
                    "kill_switch": settings.kill_switch,
                    "status": "blocked",
                },
            )
        # Even if flags are flipped later, Phase 1 has no X client — refuse.
        return AgentResult(
            success=False,
            agent_name=self.name,
            error="X publishing not implemented in Phase 1 scaffold",
            data={"published": False, "status": "not_implemented"},
        )
