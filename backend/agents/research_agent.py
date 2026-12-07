"""Research Agent stub — topic discovery & evidence gathering."""

from __future__ import annotations

from backend.agents.base import AgentContext, AgentResult, BaseAgent


class ResearchAgent(BaseAgent):
    name = "research"
    agent_type = "research"

    async def run(self, context: AgentContext) -> AgentResult:
        topic = str(context.payload.get("topic") or "ai-automation")
        return AgentResult(
            success=True,
            agent_name=self.name,
            data={
                "topic": topic,
                "summary": f"[stub] Research notes for: {topic}",
                "sources": [],
                "status": "stub",
            },
        )
