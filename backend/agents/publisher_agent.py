"""Publisher & Growth Agent — respects flags; no autonomous publish by default."""

from __future__ import annotations

from backend.agents.base import AgentContext, AgentResult, BaseAgent
from backend.config import Settings, get_settings
from backend.integrations.x_client import XClient


class PublisherAgent(BaseAgent):
    name = "publisher"
    agent_type = "publisher"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def run(self, context: AgentContext) -> AgentResult:
        settings = self.settings
        client = XClient(settings=settings)

        if settings.kill_switch:
            return AgentResult(
                success=True,
                agent_name=self.name,
                data={
                    "published": False,
                    "refused": True,
                    "reason": "KILL_SWITCH is active — refusing publish",
                    "auto_publish_enabled": settings.auto_publish_enabled,
                    "kill_switch": settings.kill_switch,
                    "credentials_configured": client.is_configured,
                    "status": "blocked",
                },
            )

        if not settings.auto_publish_enabled:
            return AgentResult(
                success=True,
                agent_name=self.name,
                data={
                    "published": False,
                    "refused": True,
                    "reason": "AUTO_PUBLISH_ENABLED=false — refusing publish",
                    "auto_publish_enabled": settings.auto_publish_enabled,
                    "kill_switch": settings.kill_switch,
                    "credentials_configured": client.is_configured,
                    "status": "blocked",
                },
            )

        # Flags allow publish, but orchestrator path still refuses live side effects
        # without going through the controlled test-publish service + approved draft.
        draft_status = (context.payload or {}).get("status")
        if draft_status != "approved":
            return AgentResult(
                success=True,
                agent_name=self.name,
                data={
                    "published": False,
                    "refused": True,
                    "reason": "orchestrator publish requires approved draft via test-publish API",
                    "auto_publish_enabled": True,
                    "kill_switch": False,
                    "credentials_configured": client.is_configured,
                    "status": "blocked",
                },
            )

        if not client.is_configured:
            return AgentResult(
                success=True,
                agent_name=self.name,
                data={
                    "published": False,
                    "refused": True,
                    "reason": "X API credentials missing: "
                    + ", ".join(client.missing_credentials),
                    "auto_publish_enabled": True,
                    "kill_switch": False,
                    "credentials_configured": False,
                    "status": "credentials_missing",
                },
            )

        return AgentResult(
            success=True,
            agent_name=self.name,
            data={
                "published": False,
                "refused": True,
                "reason": "use POST /api/publishing/test for controlled publish",
                "auto_publish_enabled": True,
                "kill_switch": False,
                "credentials_configured": True,
                "status": "use_controlled_endpoint",
            },
        )
