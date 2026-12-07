"""Production readiness gates + budget + expired-token offline behavior."""

from __future__ import annotations

import pytest

from backend.config import Settings, get_settings
from backend.integrations.x_client import XClient, XClientError
from backend.services.budget import (
    ai_work_allowed,
    get_budget_state,
    record_ai_spend,
    set_ai_spend_for_tests,
)
from backend.services.production_gates import evaluate_production_readiness, list_blockers
from backend.services.research import run_research


def test_readiness_offline_complete_with_auto_publish_false(db_session, monkeypatch):
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    monkeypatch.delenv("X_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    get_settings.cache_clear()

    readiness = evaluate_production_readiness(db_session, Settings(_env_file=None))
    assert readiness.offline_pipeline_complete is True
    assert readiness.critical_offline_gates_passed is True
    assert readiness.auto_publish_enabled is False
    assert readiness.autonomous_publish_ready is False

    gate_ids = {g.id: g for g in readiness.gates}
    assert gate_ids["auto_publish_default_false"].status == "pass"
    assert gate_ids["explicit_auto_publish_enable"].status == "pending"
    assert gate_ids["x_api_access_verified"].status == "blocked"
    assert gate_ids["quality_gate_no_bypass"].status == "pass"
    assert gate_ids["kill_switch_tested"].status == "pass"

    blocker_ids = {b.id for b in readiness.blockers}
    assert "x_access_token" in blocker_ids
    assert "explicit_auto_publish" in blocker_ids
    assert "monetization_eligibility" in blocker_ids

    # Secrets must never appear as values — only boolean flags.
    assert set(readiness.credentials.values()) <= {True, False}
    get_settings.cache_clear()


def test_blockers_api_and_readiness_api(client, monkeypatch):
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    monkeypatch.delenv("X_ACCESS_TOKEN", raising=False)
    get_settings.cache_clear()

    readiness = client.get("/api/production/readiness")
    assert readiness.status_code == 200, readiness.text
    body = readiness.json()
    assert body["phase"] == "P7"
    assert body["offline_pipeline_complete"] is True
    assert body["auto_publish_enabled"] is False
    assert body["credentials"]["x_access_token"] is False
    # Ensure no accidental secret leakage from env-shaped keys.
    dumped = readiness.text.lower()
    assert "bearer " not in dumped
    assert "ghs_" not in dumped

    blockers = client.get("/api/production/blockers")
    assert blockers.status_code == 200, blockers.text
    payload = blockers.json()
    assert payload["offline_pipeline_complete"] is True
    assert len(payload["blockers"]) >= 1
    assert payload["next_human_steps"]
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_budget_blocks_new_ai_work(db_session, monkeypatch):
    monkeypatch.setenv("DAILY_AI_BUDGET_USD", "1.0")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    set_ai_spend_for_tests(db_session, 1.0)
    state = get_budget_state(db_session, settings)
    assert state["exceeded"] is True
    allowed, reason = ai_work_allowed(db_session, settings)
    assert allowed is False
    assert "budget exceeded" in reason

    with pytest.raises(ValueError, match="budget exceeded"):
        await run_research(db_session, "should not run", persist=True)
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_budget_record_and_allow(db_session, monkeypatch):
    monkeypatch.setenv("DAILY_AI_BUDGET_USD", "5.0")
    get_settings.cache_clear()
    settings = Settings(_env_file=None)

    set_ai_spend_for_tests(db_session, 0.0)
    assert ai_work_allowed(db_session, settings)[0] is True
    state = record_ai_spend(db_session, 0.5, actor="test", reason="unit")
    assert state["spent_usd"] == 0.5
    assert state["ai_work_allowed"] is True

    output, *_rest = await run_research(db_session, "budget ok topic", persist=True)
    assert output.sources
    after = get_budget_state(db_session, settings)
    assert after["spent_usd"] >= 0.5
    get_settings.cache_clear()


def test_expired_token_stops_without_refresh(monkeypatch):
    monkeypatch.delenv("X_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("X_REFRESH_TOKEN", raising=False)
    monkeypatch.delenv("X_CLIENT_ID", raising=False)
    monkeypatch.delenv("X_CLIENT_SECRET", raising=False)
    get_settings.cache_clear()
    client = XClient(settings=Settings(_env_file=None))
    decision = client.handle_expired_token()
    assert decision["stopped"] is True
    assert decision["action"] == "stop"
    assert "refresh" in decision["reason"].lower() or "missing" in decision["reason"].lower()
    get_settings.cache_clear()


def test_expired_token_prefers_refresh_when_configured(monkeypatch):
    monkeypatch.setenv("X_REFRESH_TOKEN", "refresh-test")
    monkeypatch.setenv("X_CLIENT_ID", "cid")
    monkeypatch.setenv("X_CLIENT_SECRET", "csecret")
    get_settings.cache_clear()
    client = XClient(settings=Settings(_env_file=None))
    decision = client.handle_expired_token()
    assert decision["stopped"] is False
    assert decision["action"] == "refresh_required"
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_refresh_access_token_fails_closed_without_creds(monkeypatch):
    monkeypatch.delenv("X_REFRESH_TOKEN", raising=False)
    monkeypatch.delenv("X_CLIENT_ID", raising=False)
    monkeypatch.delenv("X_CLIENT_SECRET", raising=False)
    get_settings.cache_clear()
    client = XClient(settings=Settings(_env_file=None))
    with pytest.raises(XClientError, match="missing refresh|refusing"):
        await client.refresh_access_token()
    get_settings.cache_clear()


def test_list_blockers_helper(db_session, monkeypatch):
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    get_settings.cache_clear()
    resp = list_blockers(db_session, Settings(_env_file=None))
    assert resp.offline_pipeline_complete is True
    assert any(b.id == "explicit_auto_publish" for b in resp.blockers)
    get_settings.cache_clear()
