"""Research Agent — structured topic discovery & evidence gathering."""

from __future__ import annotations

import json
import re
from typing import Any

from backend.agents.base import AgentContext, AgentResult, BaseAgent
from backend.integrations.grok_client import GrokClient
from backend.prompts.research import RESEARCH_SYSTEM_PROMPT, build_research_user_prompt
from backend.schemas.research import ResearchAgentOutput, ResearchSource
from backend.services.topics import (
    SUPPORTED_LANGUAGES,
    resolve_selection_for_topic_string,
    slugify_ascii,
)


def _normalize_language(value: Any) -> str:
    lang = str(value or "").strip().lower()
    return lang if lang in SUPPORTED_LANGUAGES else "en"


def _local_research(topic: str, *, language: str = "en") -> ResearchAgentOutput:
    """
    Deterministic offline research payload used when xAI is not configured.

    Uses the curated AI/tech topic catalog when the topic matches; otherwise
    produces a language-aware structured pack without invented metrics.
    """
    clean = " ".join(topic.strip().split())
    lang = _normalize_language(language)
    selection = resolve_selection_for_topic_string(clean, language=lang)
    if selection is not None:
        copy = selection.copy
        slug = selection.topic_id
        sources = [
            ResearchSource(
                url="https://docs.x.ai/docs",
                title="xAI documentation (primary reference hub)"
                if lang == "en"
                else "Tài liệu xAI (kho tham chiếu gốc)",
                published_at=None,
                note="Official docs index — verify product claims against current pages"
                if lang == "en"
                else "Mục docs chính thức — kiểm tra claim sản phẩm trên trang hiện tại",
            ),
            ResearchSource(
                url="https://x.ai/",
                title="xAI official site" if lang == "en" else "Trang chính thức xAI",
                published_at=None,
                note="Company primary source for announcements"
                if lang == "en"
                else "Nguồn gốc của công ty cho thông báo",
            ),
        ]
        audience = (
            "developers and AI practitioners"
            if lang == "en"
            else "lập trình viên và người thực hành AI"
        )
        summary = (
            f"{copy.why_it_matters} Prefer primary docs before secondary commentary. "
            "No invented metrics included."
            if lang == "en"
            else f"{copy.why_it_matters} Ưu tiên docs gốc trước bình luận thứ cấp. "
            "Không bịa metric."
        )
        return ResearchAgentOutput(
            topic=copy.title,
            content_angle=copy.angle,
            audience=audience,
            why_it_matters=copy.why_it_matters,
            verified_facts=list(copy.facts)
            or [
                f"Topic under review: {copy.title}"
                if lang == "en"
                else f"Chủ đề đang xem xét: {copy.title}",
                "Primary sources should be checked before drafting promotional claims."
                if lang == "en"
                else "Cần kiểm tra nguồn gốc trước khi viết claim quảng bá.",
            ],
            sources=sources,
            freshness="catalog-local",
            commercial_opportunity="none",
            risk_level="low",
            recommendation="create",
            summary=summary,
            evidence={
                "mode": "local",
                "unverified_claims": [],
                "topic_slug": slug,
                "topic_id": selection.topic_id,
                "language": selection.language,
                "pillar": selection.pillar,
                "hook": copy.hook,
                "insight": copy.insight,
                "cta": copy.cta,
                "source_policy": "primary_preferred",
            },
        )

    slug = slugify_ascii(clean)
    if lang == "vi":
        summary = (
            f"Gói research local cho '{clean}': ưu tiên docs chính thức và thông báo gốc "
            "trước bình luận thứ cấp. Không bịa metric."
        )
        angle = f"Góc thực dụng: {clean} nghĩa là gì với builder"
        why = (
            f"{clean} liên quan tới team đang đánh giá công cụ AI và tự động hóa. "
            "Tập trung vào khả năng đã xác minh và lưu ý rõ ràng."
        )
        facts = [
            f"Chủ đề đang xem xét: {clean}",
            "Cần kiểm tra nguồn gốc trước khi viết claim quảng bá.",
            "Chế độ research local không khẳng định giá hay benchmark.",
        ]
        audience = "lập trình viên và người thực hành AI"
        source_titles = (
            "Tài liệu xAI (kho tham chiếu gốc)",
            "Trang chính thức xAI",
        )
        source_notes = (
            "Mục docs chính thức — kiểm tra claim sản phẩm trên trang hiện tại",
            "Nguồn gốc của công ty cho thông báo",
        )
    else:
        summary = (
            f"Local research pack for '{clean}': prioritize official docs and primary "
            "announcements before secondary commentary. No invented metrics included."
        )
        angle = f"Practical explainer: what {clean} means for builders"
        why = (
            f"{clean} is relevant to teams evaluating AI tooling and automation workflows. "
            "Focus on verified capabilities and clear caveats."
        )
        facts = [
            f"Topic under review: {clean}",
            "Primary sources should be checked before drafting promotional claims.",
            "No pricing or benchmark figures are asserted in local research mode.",
        ]
        audience = "developers and AI practitioners"
        source_titles = (
            "xAI documentation (primary reference hub)",
            "xAI official site",
        )
        source_notes = (
            "Official docs index — verify product claims against current pages",
            "Company primary source for announcements",
        )

    sources = [
        ResearchSource(
            url="https://docs.x.ai/docs",
            title=source_titles[0],
            published_at=None,
            note=source_notes[0],
        ),
        ResearchSource(
            url="https://x.ai/",
            title=source_titles[1],
            published_at=None,
            note=source_notes[1],
        ),
    ]
    return ResearchAgentOutput(
        topic=clean,
        content_angle=angle,
        audience=audience,
        why_it_matters=why,
        verified_facts=facts,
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
            "language": lang,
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

        evidence = context.payload.get("evidence")
        evidence_lang = (
            evidence.get("language") if isinstance(evidence, dict) else None
        )
        language = _normalize_language(context.payload.get("language") or evidence_lang)

        # Prefer local structured research unless a live client is explicitly enabled.
        if not self.grok.is_configured or not self.grok.live_calls_enabled:
            output = _local_research(topic, language=language)
            return AgentResult(success=True, agent_name=self.name, data=output.model_dump())

        completion = await self.grok.complete(
            build_research_user_prompt(topic, language=language),
            system=RESEARCH_SYSTEM_PROMPT,
        )
        parsed = _parse_model_json(completion.content)
        if parsed is None:
            # Safe fallback — never return empty sources.
            output = _local_research(topic, language=language)
            data = output.model_dump()
            data["evidence"]["model_fallback"] = True
            return AgentResult(success=True, agent_name=self.name, data=data)

        try:
            if "summary" not in parsed:
                parsed["summary"] = parsed.get("why_it_matters") or topic
            output = ResearchAgentOutput.model_validate(parsed)
            if not output.has_evidence():
                raise ValueError("missing sources")
            evidence = dict(output.evidence)
            evidence.setdefault("language", language)
            output.evidence = evidence
            return AgentResult(success=True, agent_name=self.name, data=output.model_dump())
        except Exception as exc:  # noqa: BLE001
            output = _local_research(topic, language=language)
            data = output.model_dump()
            data["evidence"]["model_parse_error"] = str(exc)
            return AgentResult(success=True, agent_name=self.name, data=data)
