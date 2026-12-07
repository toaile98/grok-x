"""Monetization & Analytics Agent — offline-first; no invented revenue."""

from __future__ import annotations

from backend.agents.base import AgentContext, AgentResult, BaseAgent
from backend.config import Settings, get_settings
from backend.schemas.monetization import MonetizationAgentOutput
from backend.services.disclosure import normalize_eligibility
from backend.services.monetization import build_eligibility_snapshot


class MonetizationAgent(BaseAgent):
    name = "monetization"
    agent_type = "monetization"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def run(self, context: AgentContext) -> AgentResult:
        """
        Produce blueprint-shaped monetization output without live network calls.

        When a DB session is supplied in context.payload["_session"], the agent
        includes local catalog/revenue summaries. Otherwise it returns eligibility
        stubs only (VN unverified).
        """
        payload = context.payload or {}
        session = payload.get("_session")
        eligibility = build_eligibility_snapshot(self.settings)

        if session is not None:
            from backend.services.monetization import build_agent_output

            output = build_agent_output(session, self.settings)
            return AgentResult(
                success=True,
                agent_name=self.name,
                data=output.model_dump(mode="json"),
            )

        status = normalize_eligibility(
            self.settings.monetization_eligibility_status, default="unverified"
        )
        output = MonetizationAgentOutput(
            affiliate_opportunities=[],
            digital_product_ideas=[],
            x_monetization_status=eligibility.x_monetization,
            actual_revenue={},
            conversion_metrics={},
            recommendations=[
                "Confirm VN affiliate / storefront / X monetization eligibility before enabling.",
                "Keep AUTO_PUBLISH_ENABLED=false until production gates pass.",
                "Never invent commission rates or claim X monetization is available.",
            ],
            confidence="low",
            eligibility=eligibility,
            status="stub",
            note=(
                f"Offline monetization stub. region={eligibility.region} "
                f"eligibility={status}. AFFILIATE_ENABLED={self.settings.affiliate_enabled}."
            ),
        )
        return AgentResult(
            success=True,
            agent_name=self.name,
            data=output.model_dump(mode="json"),
        )
