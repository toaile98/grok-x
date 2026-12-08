"""Research + Content agents produce evidence-backed bilingual drafts."""

import pytest

from backend.agents.base import AgentContext
from backend.agents.content_agent import ContentAgent
from backend.agents.research_agent import ResearchAgent
from backend.orchestrator.workflow import run_stub_pipeline
from backend.schemas.content import ContentAgentOutput
from backend.schemas.research import ResearchAgentOutput


@pytest.mark.asyncio
async def test_research_agent_includes_sources() -> None:
    result = await ResearchAgent().run(AgentContext(payload={"topic": "AI agents"}))
    assert result.success
    output = ResearchAgentOutput.model_validate(result.data)
    assert output.has_evidence()
    assert output.recommendation in {"create", "reject", "research_more"}
    assert all(s.url.startswith("http") for s in output.sources)


@pytest.mark.asyncio
async def test_content_agent_english_draft() -> None:
    research = await ResearchAgent().run(
        AgentContext(payload={"topic": "LangGraph workflows", "language": "en"})
    )
    result = await ContentAgent().run(
        AgentContext(payload={**research.data, "language": "en"})
    )
    assert result.success
    output = ContentAgentOutput.model_validate(result.data)
    assert output.language == "en"
    body = output.composed_body()
    assert body
    assert len(body) <= 280


@pytest.mark.asyncio
async def test_stub_pipeline_never_publishes() -> None:
    state = await run_stub_pipeline("automation safety")
    assert state["research"]["sources"]
    assert state["draft"]["language"] in {"en", "vi"}
    assert "decision" in state["quality"]
    assert state["publish"]["published"] is False
    assert state["publish"].get("refused") is True
