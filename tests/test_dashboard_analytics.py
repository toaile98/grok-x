"""Phase 5 dashboard + analytics API tests (actual vs estimated separation)."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from backend.config import get_settings
from backend.models import (
    ContentDraft,
    PostMetric,
    PublishedPost,
    PublishingQueueItem,
    RevenueRecord,
)
from backend.services.agent_registry import ensure_default_agents
from backend.services.analytics import AUTHORIZED_METRIC_SOURCES, is_authorized_metric_source


def test_dashboard_index_served(client) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert b"grok-x" in response.content
    assert b"Overview" in response.content


def test_dashboard_static_assets(client) -> None:
    css = client.get("/static/styles.css")
    js = client.get("/static/app.js")
    assert css.status_code == 200
    assert "shell" in css.text
    assert js.status_code == 200
    assert "analytics" in js.text


def test_overview_and_settings_safe_defaults(client) -> None:
    overview = client.get("/api/dashboard/overview")
    assert overview.status_code == 200
    body = overview.json()
    assert body["counts"]["content_drafts"] == 0
    assert body["safety"]["auto_publish_enabled"] is False
    assert body["safety"]["publishing_jobs_allowed"] is False
    assert body["safety"]["x_credentials_configured"] is False

    settings = client.get("/api/dashboard/settings")
    assert settings.status_code == 200
    payload = settings.json()
    assert payload["feature_flags"]["AUTO_PUBLISH_ENABLED"] is False
    assert payload["feature_flags"]["AFFILIATE_ENABLED"] is False
    assert payload["xai_key_configured"] is False
    assert "never invented" in payload["credentials_note"].lower()


def test_agents_list_seeds_defaults(client, db_session) -> None:
    response = client.get("/api/agents")
    assert response.status_code == 200
    names = sorted(row["name"] for row in response.json())
    assert names == ["content", "monetization", "publisher", "quality", "research"]

    runs = client.get("/api/agents/runs")
    assert runs.status_code == 200
    assert runs.json() == []


def test_analytics_separates_actual_and_estimated(client, db_session) -> None:
    # Seed a published post + stub metric (must NOT count as actual engagement)
    # and an authorized metric (must count).
    draft = ContentDraft(
        content_key=f"dash-{uuid4().hex[:8]}",
        version=1,
        body="Dashboard analytics fixture post body for tests.",
        status="published",
    )
    db_session.add(draft)
    db_session.flush()

    post = PublishedPost(
        content_draft_id=draft.id,
        x_post_id=f"x-{uuid4().hex[:10]}",
        raw_response={"fixture": True},
    )
    db_session.add(post)
    db_session.flush()

    db_session.add(
        PostMetric(
            published_post_id=post.id,
            impressions=9999,
            likes=999,
            reposts=99,
            replies=9,
            source="stub",
        )
    )
    db_session.add(
        PostMetric(
            published_post_id=post.id,
            impressions=10,
            likes=2,
            reposts=1,
            replies=0,
            source="x_api",
        )
    )
    db_session.add(
        RevenueRecord(
            source="fixture_actual",
            gross_amount=Decimal("12.50"),
            fees=Decimal("1.00"),
            refunds=Decimal("0"),
            net_amount=Decimal("11.50"),
            is_actual=True,
        )
    )
    db_session.add(
        RevenueRecord(
            source="fixture_estimate_excluded",
            gross_amount=Decimal("1000"),
            fees=Decimal("0"),
            refunds=Decimal("0"),
            net_amount=Decimal("1000"),
            is_actual=False,
        )
    )
    db_session.commit()

    summary = client.get("/api/analytics/summary")
    assert summary.status_code == 200
    data = summary.json()

    assert data["actual"]["kind"] == "actual"
    assert data["estimated"]["kind"] == "estimated"
    assert data["actual"]["available"] is True
    assert data["actual"]["published_posts"] == 1
    assert data["actual"]["engagement"]["impressions"] == 10
    assert data["actual"]["engagement"]["likes"] == 2
    assert data["actual"]["engagement"]["metric_rows"] == 1
    assert "x_api" in data["actual"]["engagement"]["sources"]
    assert float(data["actual"]["revenue"]["net_amount"]) == 11.5
    assert data["actual"]["revenue"]["record_count"] == 1

    # Estimated bucket must stay unavailable — no fake monetization
    assert data["estimated"]["available"] is False
    assert "never" in data["estimated"]["note"].lower() or "unavailable" in data[
        "estimated"
    ]["note"].lower()
    assert data["estimated"]["placeholders"] == {}

    metrics = client.get("/api/analytics/metrics")
    assert metrics.status_code == 200
    flagged = {row["source"]: row["is_authorized_actual"] for row in metrics.json()}
    assert flagged["stub"] is False
    assert flagged["x_api"] is True

    revenue = client.get("/api/analytics/revenue?actual_only=true")
    assert revenue.status_code == 200
    assert len(revenue.json()) == 1
    assert revenue.json()[0]["is_actual"] is True


def test_authorized_metric_sources_helper() -> None:
    assert is_authorized_metric_source("x_api")
    assert is_authorized_metric_source("X_Official_API")
    assert not is_authorized_metric_source("stub")
    assert not is_authorized_metric_source("demo")
    assert "x_api" in AUTHORIZED_METRIC_SOURCES


def test_queue_section_apis_still_safe(client, db_session) -> None:
    ensure_default_agents(db_session)
    draft = ContentDraft(
        content_key=f"q-{uuid4().hex[:8]}",
        version=1,
        body="Queued draft body used only for listing fixtures.",
        status="approved",
    )
    db_session.add(draft)
    db_session.flush()
    db_session.add(
        PublishingQueueItem(
            content_draft_id=draft.id,
            status="queued",
            idempotency_key=f"publish:{draft.id}:fixture",
        )
    )
    db_session.commit()

    queue = client.get("/api/publishing/queue")
    assert queue.status_code == 200
    assert len(queue.json()) == 1

    # Safety defaults remain off
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.auto_publish_enabled is False

    safety = client.get("/api/publishing/safety")
    assert safety.status_code == 200
    assert safety.json()["publishing_jobs_allowed"] is False


def test_empty_analytics_has_no_fake_numbers(client) -> None:
    response = client.get("/api/analytics/summary")
    assert response.status_code == 200
    data = response.json()
    assert data["actual"]["published_posts"] == 0
    assert data["actual"]["engagement"]["impressions"] == 0
    assert data["actual"]["revenue"]["record_count"] == 0
    assert data["estimated"]["available"] is False
    assert data["estimated"]["placeholders"] == {}
