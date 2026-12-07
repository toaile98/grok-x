"""Content Creator Agent stub — draft generation."""

from __future__ import annotations

from backend.agents.base import AgentContext, AgentResult, BaseAgent


class ContentAgent(BaseAgent):
    name = "content"
    agent_type = "content"

    async def run(self, context: AgentContext) -> AgentResult:
        topic = str(context.payload.get("topic") or "ai-automation")
        return AgentResult(
            success=True,
            agent_name=self.name,
            data={
                "format": "tweet",
                "body": f"[stub] Draft about {topic}",
                "language": "en",
                "version": 1,
                "status": "stub",
            },
        )
