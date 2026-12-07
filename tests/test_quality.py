"""Deterministic quality gates + persistence + audit."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from backend.agents.base import AgentContext
from backend.agents.quality_agent import QualityAgent
from backend.config import Settings, get_settings
from backend.models import AuditLog, ContentDraft, QualityCheck
from backend.schemas.content import ContentDraftCreate
from backend.services import content as content_service
from backend.services import quality as quality_service
from backend.services.quality_gates import evaluate_quality_payload


def _good_payload(**overrides):
    base = {
        "body": (
            "AI agents are changing how teams automate research and publishing workflows "
            "with clearer guardrails."
        ),
        "format": "tweet",
        "language": "en",
        "status": "draft",
        "is_duplicate": False,
        "sources": [{"url": "https://docs.x.ai/", "title": "xAI docs"}],
        "affiliate_candidate": False,
    }
    base.update(overrides)
    return base


def test_gate_approves_supported_draft() -> None:
    gate = evaluate_quality_payload(_good_payload())
    assert gate.compliance_passed is True
    assert gate.decision == "APPROVED"
    assert gate.passed is True
    assert gate.score >= gate.score_min


def test_gate_rejects_missing_sources() -> None:
    gate = evaluate_quality_payload(_good_payload(sources=[]))
    assert gate.passed is False
    assert gate.decision == "REJECTED"
    assert any(c.name == "source_references" and not c.passed for c in gate.checks)


def test_gate_rejects_oversize_and_bad_url() -> None:
    long_body = "x" * 300
    gate = evaluate_quality_payload(
        _good_payload(body=long_body, sources=[{"url": "javascript:alert(1)"}])
    )
    assert gate.decision == "REJECTED"
    names = {c.name for c in gate.checks if not c.passed}
    assert "character_limit" in names
    assert "url_safety" in names


def test_gate_requires_affiliate_disclosure() -> None:
    gate = evaluate_quality_payload(
        _good_payload(
            affiliate_candidate=True,
            affiliate_disclosure="",
            body="Try this AI tool https://example.com/ref",
        )
    )
    assert gate.decision == "REJECTED"
    assert any(c.name == "affiliate_disclosure" and not c.passed for c in gate.checks)

    ok = evaluate_quality_payload(
        _good_payload(
            affiliate_candidate=True,
            affiliate_disclosure="Affiliate link — I may earn a commission if you purchase.",
            body="Try this AI tool https://example.com/ref",
            sources=[{"url": "https://example.com/ref"}],
        )
    )
    assert ok.compliance_passed is True


def test_gate_rejects_duplicate_flag() -> None:
    gate = evaluate_quality_payload(_good_payload(is_duplicate=True))
    assert gate.decision == "REJECTED"


@pytest.mark.asyncio
async def test_quality_agent_uses_deterministic_gates() -> None:
    result = await QualityAgent().run(AgentContext(payload=_good_payload()))
    assert result.success
    assert result.data["decision"] == "APPROVED"
    assert result.data["checks"]


@pytest.mark.asyncio
async def test_quality_persists_check_and_audit(db_session, monkeypatch) -> None:
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    get_settings.cache_clear()

    draft, _ = content_service.create_draft(
        db_session,
        ContentDraftCreate(
            body=_good_payload()["body"],
            format="tweet",
            language="en",
            metadata={"sources": [{"url": "https://docs.x.ai/", "title": "xAI"}]},
        ),
    )
    gate, check, run_id = await quality_service.run_quality_on_draft(
        db_session, draft.id, actor="test"
    )
    db_session.commit()

    assert gate.passed is True
    assert check.decision == "APPROVED"
    assert run_id is not None
    refreshed = db_session.get(ContentDraft, draft.id)
    assert refreshed is not None and refreshed.status == "approved"

    stored = db_session.scalars(
        select(QualityCheck).where(QualityCheck.content_draft_id == draft.id)
    ).one()
    assert stored.passed is True
    audits = list(
        db_session.scalars(select(AuditLog).where(AuditLog.action == "quality.check"))
    )
    assert len(audits) == 1
    assert audits[0].details["decision"] == "APPROVED"


def test_quality_api_run(client) -> None:
    create = client.post(
        "/api/content/drafts",
        json={
            "body": _good_payload()["body"],
            "format": "tweet",
            "language": "en",
            "metadata": {"sources": [{"url": "https://example.com/a"}]},
        },
    )
    assert create.status_code == 200, create.text
    draft_id = create.json()["id"]

    resp = client.post(f"/api/quality/drafts/{draft_id}/run", json={"actor": "api-test"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["passed"] is True
    assert body["decision"] == "APPROVED"

    listed = client.get("/api/quality/checks", params={"content_draft_id": draft_id})
    assert listed.status_code == 200
    assert len(listed.json()) >= 1


def test_score_below_min_needs_review(monkeypatch) -> None:
    monkeypatch.setenv("QUALITY_SCORE_MIN", "99")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)
    # Soft failure only (short body) → compliance ok but score < 99
    gate = evaluate_quality_payload(
        {
            "body": "Short but sourced AI note with enough? wait",
            "language": "en",
            "format": "tweet",
            "sources": [{"url": "https://example.com"}],
        },
        settings=settings,
    )
    # Ensure soft path: body may be >=40; force by making compliance pass with low score
    if gate.score >= 99:
        # Deduct via empty soft path — re-evaluate with short body under 40
        gate = evaluate_quality_payload(
            {
                "body": "AI tip with source link ok",
                "language": "en",
                "format": "tweet",
                "sources": [{"url": "https://example.com"}],
            },
            settings=settings,
        )
    assert gate.compliance_passed is True
    assert gate.decision == "NEEDS_REVIEW"
    assert gate.passed is False
    get_settings.cache_clear()
