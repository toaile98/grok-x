"""Bilingual AI/tech topics, offline generators, smart trim, language gates."""

from __future__ import annotations

import pytest

from backend.agents.base import AgentContext
from backend.agents.content_agent import ContentAgent
from backend.agents.research_agent import ResearchAgent
from backend.config import Settings, get_settings
from backend.schemas.content import ContentAgentOutput
from backend.schemas.pipeline import PipelineRequest
from backend.schemas.research import ResearchAgentOutput
from backend.services import draft_scheduler
from backend.services.pipeline import run_research_to_draft
from backend.services.quality_gates import evaluate_quality_payload
from backend.services.topics import list_topics, select_scheduled_topic
from backend.services.tweet_compose import compose_tweet, trim_preserving_suffix


def test_topic_catalog_has_bilingual_ai_tech_entries() -> None:
    topics = list_topics()
    assert len(topics) >= 30
    languages = set()
    for topic in topics:
        assert topic.get("id")
        assert "en" in topic and "vi" in topic
        assert topic["en"].get("hook") and topic["en"].get("cta")
        assert topic["vi"].get("hook") and topic["vi"].get("cta")
        languages.update(topic.get("languages") or [])
    assert "en" in languages and "vi" in languages


def test_compose_tweet_keeps_full_cta() -> None:
    hook = "A" * 40
    insight = "B" * 220
    cta = "What will you try first?"
    body = compose_tweet(hook, insight, cta, limit=280)
    assert len(body) <= 280
    assert body.endswith(cta)
    assert "…" not in body


def test_trim_preserving_suffix_never_chops_cta() -> None:
    prefix = "Practical note about retrieval quality for product Q&A systems that keep growing forever"
    cta = "Are you stuck on retrieval quality or model style?"
    body = trim_preserving_suffix(prefix * 3, cta, limit=280)
    assert len(body) <= 280
    assert body.endswith(cta)


@pytest.mark.asyncio
async def test_local_generators_emit_vietnamese() -> None:
    research = await ResearchAgent().run(
        AgentContext(payload={"topic": "rag-vs-fine-tuning", "language": "vi"})
    )
    assert research.success
    output = ResearchAgentOutput.model_validate(research.data)
    assert output.evidence.get("language") == "vi"
    assert output.evidence.get("topic_id") == "rag-vs-fine-tuning"
    assert "RAG" in output.topic or "rag" in output.topic.lower() or "fine" in output.topic.lower()

    content = await ContentAgent().run(AgentContext(payload={**research.data, "language": "vi"}))
    assert content.success
    draft = ContentAgentOutput.model_validate(content.data)
    assert draft.language == "vi"
    assert len(draft.composed_body()) <= 280
    assert draft.call_to_action
    assert draft.composed_body().endswith(draft.call_to_action) or draft.call_to_action in draft.composed_body()
    assert "…" not in draft.composed_body()


@pytest.mark.asyncio
async def test_local_generators_emit_english_catalog_topic() -> None:
    research = await ResearchAgent().run(
        AgentContext(payload={"topic": "eval-harness-agents", "language": "en"})
    )
    content = await ContentAgent().run(AgentContext(payload={**research.data, "language": "en"}))
    draft = ContentAgentOutput.model_validate(content.data)
    assert draft.language == "en"
    assert "eval" in draft.composed_body().lower() or "golden" in draft.composed_body().lower()
    assert len(draft.composed_body()) <= 280


def test_quality_gate_accepts_vietnamese() -> None:
    gate = evaluate_quality_payload(
        {
            "body": (
                "Hầu hết bot hỏi đáp sản phẩm không cần fine-tune. "
                "Bắt đầu với RAG trên docs. Bạn đang kẹt ở đâu?"
            ),
            "format": "tweet",
            "language": "vi",
            "status": "draft",
            "is_duplicate": False,
            "sources": [{"url": "https://docs.x.ai/", "title": "xAI docs"}],
            "affiliate_candidate": False,
        }
    )
    assert gate.compliance_passed is True
    assert gate.decision == "APPROVED"
    assert any(c.name == "language_supported" and c.passed for c in gate.checks)


def test_quality_gate_rejects_unsupported_language() -> None:
    gate = evaluate_quality_payload(
        {
            "body": "Un post en français sur les agents IA et les outils pour builders.",
            "language": "fr",
            "format": "tweet",
            "sources": [{"url": "https://example.com"}],
        }
    )
    assert gate.decision == "REJECTED"
    assert any(c.name == "language_supported" and not c.passed for c in gate.checks)


@pytest.mark.asyncio
async def test_scheduled_topic_rotates_without_timestamp_stub(db_session, monkeypatch) -> None:
    monkeypatch.setenv("DRAFT_SCHEDULE_ENABLED", "true")
    monkeypatch.setenv("KILL_SWITCH", "false")
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    monkeypatch.delenv("DRAFT_DEFAULT_LANGUAGE", raising=False)
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    first = select_scheduled_topic(db_session, tick_index=0)
    assert first.topic_id
    assert first.language in {"en", "vi"}
    assert "local scheduled draft" not in first.title.lower()

    result = await draft_scheduler.run_draft_schedule_tick(
        db_session,
        actor="test",
        settings=settings,
    )
    db_session.commit()
    assert result["allowed"] is True
    assert result["published"] is False
    assert result["auto_publish_enabled"] is False
    assert result["draft_id"] is not None
    assert result["language"] in {"en", "vi"}
    assert result["topic_id"]
    assert "local scheduled draft" not in (result["topic"] or "").lower()
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_pipeline_respects_language_and_dedupes(db_session) -> None:
    from fastapi import HTTPException

    first = await run_research_to_draft(
        db_session,
        PipelineRequest(topic="rag-vs-fine-tuning", language="en", persist=True),
    )
    db_session.commit()
    assert first.content_draft is not None
    assert first.content_draft.language == "en"
    assert first.halted is False

    with pytest.raises(HTTPException) as excinfo:
        await run_research_to_draft(
            db_session,
            PipelineRequest(topic="rag-vs-fine-tuning", language="en", persist=True),
        )
    assert excinfo.value.status_code == 409

    vi = await run_research_to_draft(
        db_session,
        PipelineRequest(topic="rag-vs-fine-tuning", language="vi", persist=True),
    )
    db_session.commit()
    assert vi.content_draft is not None
    assert vi.content_draft.language == "vi"
    assert vi.halted is False
