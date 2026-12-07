"""Research Agent — structured topic discovery & evidence gathering."""

from __future__ import annotations

import json
import re
from typing import Any

from backend.agents.base import AgentContext, AgentResult, BaseAgent
from backend.integrations.grok_client import GrokClient
from backend.prompts.research import RESEARCH_SYSTEM_PROMPT, build_research_user_prompt
from backend.schemas.research import ResearchAgentOutput, ResearchSource


def _local_research(topic: str) -> ResearchAgentOutput:
    """
    Deterministic offline research payload used when xAI is not configured.

    Produces evidence-backed structure with primary-source style URLs.
    Does not invent statistics or pricing.
    """
    clean = " ".join(topic.strip().split())
    slug = re.sub(r"[^a-z0-9]+", "-", clean.lower()).strip("-") or "ai-topic"
    sources = [
        ResearchSource(
            url="https://docs.x.ai/docs",
            title="xAI documentation (primary reference hub)",
            published_at=None,
            note="Official docs index — verify product claims against current pages",
        ),
        ResearchSource(
            url="https://x.ai/",
            title="xAI official site",
            published_at=None,
            note="Company primary source for announcements",
        ),
    ]
    summary = (
        f"Local research pack for '{clean}': prioritize official docs and primary "
        f"announcements before secondary commentary. No invented metrics included."
    )
    return ResearchAgentOutput(
        topic=clean,
        content_angle=f"Practical explainer: what {clean} means for builders",
        audience="developers and AI practitioners",
        why_it_matters=(
            f"{clean} is relevant to teams evaluating AI tooling and automation workflows. "
            "Focus on verified capabilities and clear caveats."
        ),
        verified_facts=[
            f"Topic under review: {clean}",
            "Primary sources should be checked before drafting promotional claims.",
            "No pricing or benchmark figures are asserted in local research mode.",
        ],
        sources=sources,
        freshness="local-generated",
        commercial_opportunity="none",
        risk_level="low",
        recommendation="create",
        summary=summary,
        evidence={
            "mode": "local",
            "unverified_claims": [],
            "topic_slug": slug,
            "source_policy": "primary_preferred",
        },
    )


def _parse_model_json(raw: str) -> dict[str, Any] | None:
    text = raw.strip()
    if not text:
        return None
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None


class ResearchAgent(BaseAgent):
    name = "research"
    agent_type = "research"

    def __init__(self, grok: GrokClient | None = None) -> None:
        self.grok = grok or GrokClient()

    async def run(self, context: AgentContext) -> AgentResult:
        topic = str(context.payload.get("topic") or "ai-automation").strip()
        if not topic:
            return AgentResult(
                success=False,
                agent_name=self.name,
                error="topic is required",
            )

        # Prefer local structured research unless a live client is explicitly enabled.
        if not self.grok.is_configured or not self.grok.live_calls_enabled:
            output = _local_research(topic)
            return AgentResult(success=True, agent_name=self.name, data=output.model_dump())

        completion = await self.grok.complete(
            build_research_user_prompt(topic),
            system=RESEARCH_SYSTEM_PROMPT,
        )
        parsed = _parse_model_json(completion.content)
        if parsed is None:
            # Safe fallback — never return empty sources.
            output = _local_research(topic)
            data = output.model_dump()
            data["evidence"]["model_fallback"] = True
            return AgentResult(success=True, agent_name=self.name, data=data)

        try:
            if "summary" not in parsed:
                parsed["summary"] = parsed.get("why_it_matters") or topic
            output = ResearchAgentOutput.model_validate(parsed)
            if not output.has_evidence():
                raise ValueError("missing sources")
            return AgentResult(success=True, agent_name=self.name, data=output.model_dump())
        except Exception as exc:  # noqa: BLE001
            output = _local_research(topic)
            data = output.model_dump()
            data["evidence"]["model_parse_error"] = str(exc)
            return AgentResult(success=True, agent_name=self.name, data=data)
