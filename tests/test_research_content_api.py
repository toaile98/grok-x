"""API coverage for research items, drafts, versioning, duplicates, agent_runs."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from backend.schemas.pipeline import PipelineRequest
from backend.services.pipeline import run_research_to_draft


def test_research_run_and_list(client) -> None:
    response = client.post("/api/research/run", json={"topic": "Grok API tools", "persist": True})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["topic"] == "Grok API tools"
    assert body["sources"]
    assert body["agent_run_id"]
    assert body["status"] == "approved"

    listed = client.get("/api/research/items")
    assert listed.status_code == 200
    assert len(listed.json()) >= 1

    fetched = client.get(f"/api/research/items/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == body["id"]


def test_pipeline_persists_draft_and_runs(client) -> None:
    response = client.post(
        "/api/pipeline/research-to-draft",
        json={"topic": "AI workflow automation", "persist": True},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["auto_publish_enabled"] is False
    assert body["research_item"] is not None
    assert body["content_draft"] is not None
    assert body["content_draft"]["language"] in {"en", "vi"}
    assert body["content_draft"]["version"] == 1
    assert body["research_run_id"]
    assert body["content_run_id"]
    assert body["halted"] is False

    runs = client.get("/api/agent-runs")
    assert runs.status_code == 200
    assert len(runs.json()) >= 2


def test_content_versioning(client) -> None:
    created = client.post(
        "/api/pipeline/research-to-draft",
        json={"topic": "Developer productivity AI", "persist": True},
    )
    assert created.status_code == 200, created.text
    draft = created.json()["content_draft"]
    content_key = draft["content_key"]

    v2 = client.post(
        f"/api/content/drafts/{content_key}/versions",
        json={"body": "Updated original English take on developer productivity AI tools.", "force": True},
    )
    assert v2.status_code == 200, v2.text
    assert v2.json()["version"] == 2
    assert v2.json()["content_key"] == content_key

    listed = client.get("/api/content/drafts", params={"content_key": content_key})
    assert listed.status_code == 200
    versions = {row["version"] for row in listed.json()}
    assert versions == {1, 2}


def test_duplicate_check_blocks_second_identical_body(client) -> None:
    first = client.post(
        "/api/pipeline/research-to-draft",
        json={"topic": "Unique topic for dup test AAA", "persist": True},
    )
    assert first.status_code == 200, first.text
    body = first.json()["content_draft"]["body"]

    dup_check = client.post("/api/content/duplicates/check", json={"body": body})
    assert dup_check.status_code == 200
    assert dup_check.json()["is_duplicate"] is True
    assert dup_check.json()["match_type"] == "exact_hash"

    blocked = client.post(
        "/api/content/drafts",
        json={"body": body, "content_key": "forced-dup-key"},
    )
    assert blocked.status_code == 409

    forced = client.post(
        "/api/content/drafts",
        json={"body": body, "content_key": "forced-dup-key", "force": True},
    )
    assert forced.status_code == 200
    assert forced.json()["is_duplicate"] is True
    assert forced.json()["status"] == "duplicate"


@pytest.mark.asyncio
async def test_service_pipeline_roundtrip(db_session: Session) -> None:
    result = await run_research_to_draft(
        db_session,
        PipelineRequest(topic="Evaluation harnesses for agents", persist=True),
    )
    db_session.commit()
    assert result.research_item is not None
    assert result.content_draft is not None
    assert result.research_run_id is not None
    assert result.content_run_id is not None
