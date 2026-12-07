"""App and package import smoke tests."""

from backend.agents import (
    ContentAgent,
    MonetizationAgent,
    PublisherAgent,
    QualityAgent,
    ResearchAgent,
)
from backend.integrations.affiliate_client import AffiliateClient
from backend.integrations.grok_client import GrokClient
from backend.integrations.x_client import XClient
from backend.main import app, create_app
from backend.models import Agent, AuditLog, ContentDraft, QualityCheck, ResearchItem
from backend.orchestrator.workflow import build_workflow


def test_create_app_imports() -> None:
    application = create_app()
    assert application.title
    assert app is not None


def test_agents_instantiate() -> None:
    agents = [
        ResearchAgent(),
        ContentAgent(),
        QualityAgent(),
        PublisherAgent(),
        MonetizationAgent(),
    ]
    assert [a.name for a in agents] == [
        "research",
        "content",
        "quality",
        "publisher",
        "monetization",
    ]


def test_models_and_integrations_importable() -> None:
    assert Agent.__tablename__ == "agents"
    assert ResearchItem.__tablename__ == "research_items"
    assert ContentDraft.__tablename__ == "content_drafts"
    assert QualityCheck.__tablename__ == "quality_checks"
    assert AuditLog.__tablename__ == "audit_logs"
    assert GrokClient().is_configured is False
    assert XClient().is_configured is False
    assert AffiliateClient().is_configured is False


def test_workflow_builder_callable() -> None:
    # May return compiled graph or None if langgraph missing; must not raise.
    build_workflow()
