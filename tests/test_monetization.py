"""Phase 6 monetization — disclosure, eligibility, revenue typing, stubs."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from backend.agents.base import AgentContext
from backend.agents.monetization_agent import MonetizationAgent
from backend.config import Settings, get_settings
from backend.integrations.affiliate_client import AffiliateClient
from backend.schemas.monetization import RevenueRecordCreate
from backend.services.disclosure import enforce_disclosure_for_content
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


def test_eligibility_defaults_unverified_vn(client) -> None:
    resp = client.get("/api/monetization/eligibility")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "unverified"
    assert body["region"] == "VN"
    assert body["x_monetization"] == "unverified"
    assert body["affiliate_enabled"] is False
    assert body["affiliate_network_configured"] is False
    assert "unverified" in body["note"].lower() or "unknown" in body["note"].lower()


def test_monetization_summary_no_estimated_claims(client) -> None:
    resp = client.get("/api/monetization/summary")
    assert resp.status_code == 200
    body = resp.json()
    assert body["estimated_available"] is False
    assert body["actual_revenue_records"] == 0
    assert "not claimed" in body["x_monetization_claim"].lower()


def test_affiliate_product_rejects_invalid_url(client) -> None:
    bad = client.post(
        "/api/monetization/affiliate/products",
        json={"name": "Bad", "url": "javascript:alert(1)"},
    )
    assert bad.status_code == 400

    ok = client.post(
        "/api/monetization/affiliate/products",
        json={
            "name": "Example AI Tool",
            "url": "https://example.com/ref/ai",
            "network": "stub",
            "eligibility_status": "eligible",  # coerced to unverified without user confirm
        },
    )
    assert ok.status_code == 200, ok.text
    product = ok.json()
    assert product["eligibility_status"] == "unverified"
    assert product["active"] is False  # AFFILIATE_ENABLED=false


def test_affiliate_click_and_list(client) -> None:
    created = client.post(
        "/api/monetization/affiliate/products",
        json={"name": "Click Tool", "url": "https://example.com/click"},
    ).json()
    click = client.post(
        "/api/monetization/affiliate/clicks",
        json={"affiliate_product_id": created["id"], "referrer": "https://x.com/"},
    )
    assert click.status_code == 200
    assert click.json()["converted"] is False

    listed = client.get("/api/monetization/affiliate/clicks")
    assert listed.status_code == 200
    assert len(listed.json()) >= 1


def test_digital_product_crud(client) -> None:
    created = client.post(
        "/api/monetization/digital-products",
        json={
            "name": "AI Automation Starter Kit",
            "description": "Hypothesis product brief — not a validated price.",
            "price_usd": "19.00",
            "status": "brief",
            "url": "https://example.com/kit",
        },
    )
    assert created.status_code == 200, created.text
    product = created.json()
    assert product["eligibility_status"] == "unverified"
    assert product["status"] == "brief"

    listed = client.get("/api/monetization/digital-products")
    assert any(p["id"] == product["id"] for p in listed.json())


def test_revenue_gross_fees_net_validation(client) -> None:
    bad = client.post(
        "/api/monetization/revenue",
        json={
            "source": "affiliate",
            "gross_amount": "100.00",
            "fees": "10.00",
            "refunds": "5.00",
            "net_amount": "99.00",  # wrong
            "is_actual": True,
        },
    )
    assert bad.status_code == 422

    ok = client.post(
        "/api/monetization/revenue",
        json={
            "source": "affiliate",
            "gross_amount": "100.00",
            "fees": "10.00",
            "refunds": "5.00",
            # net inferred = 85
            "is_actual": True,
        },
    )
    assert ok.status_code == 200, ok.text
    row = ok.json()
    assert Decimal(row["net_amount"]) == Decimal("85.00")
    assert row["is_actual"] is True

    summary = client.get("/api/monetization/summary").json()
    assert summary["actual_revenue_records"] == 1
    assert Decimal(summary["actual_revenue_net"]) == Decimal("85.00")


def test_revenue_schema_unit() -> None:
    row = RevenueRecordCreate(
        source="digital",
        gross_amount=Decimal("29.00"),
        fees=Decimal("2.90"),
        refunds=Decimal("0"),
    )
    assert row.net_amount == Decimal("26.10")
    with pytest.raises(ValidationError):
        RevenueRecordCreate(
            source="digital",
            gross_amount=Decimal("29.00"),
            fees=Decimal("1.00"),
            refunds=Decimal("0"),
            net_amount=Decimal("20.00"),
        )


def test_content_path_blocks_missing_disclosure(client) -> None:
    resp = client.post(
        "/api/content/drafts",
        json={
            "body": "Try this AI coding assistant https://example.com/ref",
            "format": "tweet",
            "language": "en",
            "metadata": {
                "sources": [{"url": "https://example.com/ref"}],
                "affiliate_candidate": True,
                "affiliate_disclosure": "",
            },
        },
    )
    assert resp.status_code == 400
    assert "disclosure" in resp.text.lower()


def test_content_path_allows_disclosed_affiliate(client) -> None:
    resp = client.post(
        "/api/content/drafts",
        json={
            "body": (
                "Try this AI coding assistant for clearer refactors "
                "https://example.com/ref"
            ),
            "format": "tweet",
            "language": "en",
            "metadata": {
                "sources": [{"url": "https://example.com/ref"}],
                "affiliate_candidate": True,
                "affiliate_disclosure": (
                    "Affiliate link — I may earn a commission if you purchase."
                ),
            },
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["metadata_json"]["affiliate_candidate"] is True


def test_quality_blocks_missing_disclosure_and_catalog_url(client) -> None:
    product = client.post(
        "/api/monetization/affiliate/products",
        json={"name": "Catalog Tool", "url": "https://partner.example/ai-tool"},
    ).json()

    # Draft mentions catalog URL but no disclosure / affiliate_candidate flag
    draft = client.post(
        "/api/content/drafts",
        json={
            "body": (
                "This AI workflow kit pairs well with https://partner.example/ai-tool "
                "for solo builders."
            ),
            "format": "tweet",
            "language": "en",
            "metadata": {"sources": [{"url": "https://partner.example/ai-tool"}]},
        },
    )
    assert draft.status_code == 200, draft.text
    draft_id = draft.json()["id"]

    quality = client.post(f"/api/quality/drafts/{draft_id}/run", json={"actor": "test"})
    assert quality.status_code == 200
    body = quality.json()
    assert body["passed"] is False
    assert body["decision"] == "REJECTED"
    items = body["checks"].get("items") or []
    assert any(c["name"] == "affiliate_disclosure" and not c["passed"] for c in items)
    _ = product


def test_quality_gate_unit_disclosure() -> None:
    gate = evaluate_quality_payload(
        _good_payload(
            affiliate_candidate=True,
            affiliate_disclosure="",
            body="Try this AI tool https://example.com/ref",
        )
    )
    assert gate.decision == "REJECTED"

    ok = evaluate_quality_payload(
        _good_payload(
            affiliate_candidate=True,
            affiliate_disclosure="Affiliate link — I may earn a commission if you purchase.",
            body="Try this AI tool https://example.com/ref",
            sources=[{"url": "https://example.com/ref"}],
        )
    )
    assert ok.compliance_passed is True


def test_disclosure_helper_rejects_bad_url() -> None:
    ok, reason, _meta = enforce_disclosure_for_content(
        body="Buy now",
        metadata={
            "affiliate_candidate": True,
            "affiliate_disclosure": "Affiliate link — I may earn a commission.",
            "affiliate_links": ["javascript:evil"],
        },
    )
    assert ok is False
    assert "url" in reason.lower()


def test_affiliate_client_stub_without_credentials() -> None:
    client = AffiliateClient(Settings(_env_file=None))
    assert client.is_configured is False
    status = client.status()
    assert status.stub is True
    assert "AFFILIATE_NETWORK_API_KEY" in status.missing_env_vars
    lookup = client.list_programs()
    assert lookup.stub is True
    assert lookup.programs == []


@pytest.mark.asyncio
async def test_monetization_agent_stub_output() -> None:
    result = await MonetizationAgent(Settings(_env_file=None)).run(AgentContext(payload={}))
    assert result.success
    assert result.data["x_monetization_status"] == "unverified"
    assert result.data["status"] == "stub"
    assert result.data["actual_revenue"] == {}


@pytest.mark.asyncio
async def test_monetization_agent_with_session(client, db_session) -> None:
    client.post(
        "/api/monetization/digital-products",
        json={"name": "Prompt Pack", "price_usd": "9.00", "status": "brief"},
    )
    result = await MonetizationAgent().run(AgentContext(payload={"_session": db_session}))
    assert result.success
    assert result.data["eligibility"]["region"] == "VN"
    assert result.data["x_monetization_status"] == "unverified"
    ideas = result.data["digital_product_ideas"]
    assert isinstance(ideas, list)


def test_dashboard_includes_monetization_hooks(client) -> None:
    overview = client.get("/api/dashboard/overview").json()
    assert "affiliate_products" in overview["counts"]
    assert overview["monetization_eligibility"]["status"] == "unverified"

    settings = client.get("/api/dashboard/settings").json()
    assert settings["monetization_eligibility_status"] == "unverified"
    assert settings["affiliate_network_configured"] is False
    assert settings["feature_flags"]["AFFILIATE_ENABLED"] is False
    assert settings["feature_flags"]["AUTO_PUBLISH_ENABLED"] is False


def test_dashboard_ui_mentions_monetization(client) -> None:
    html = client.get("/")
    assert html.status_code == 200
    assert b"Monetization" in html.content
    js = client.get("/static/app.js")
    assert b"/api/monetization/eligibility" in js.content


def test_config_monetization_defaults(monkeypatch) -> None:
    for key in (
        "AFFILIATE_ENABLED",
        "AUTO_PUBLISH_ENABLED",
        "MONETIZATION_ELIGIBILITY_STATUS",
        "X_MONETIZATION_ELIGIBILITY",
        "AFFILIATE_NETWORK_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()
    settings = Settings(_env_file=None)
    assert settings.affiliate_enabled is False
    assert settings.auto_publish_enabled is False
    assert settings.monetization_eligibility_status == "unverified"
    assert settings.x_monetization_eligibility == "unverified"
    assert settings.affiliate_network_configured() is False
    get_settings.cache_clear()
