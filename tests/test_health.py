"""Health endpoint returns safe flag state."""

from fastapi.testclient import TestClient

from backend.config import get_settings
from backend.main import create_app


def test_health_endpoint_reports_safe_defaults(monkeypatch) -> None:
    monkeypatch.delenv("AUTO_PUBLISH_ENABLED", raising=False)
    monkeypatch.delenv("KILL_SWITCH", raising=False)
    get_settings.cache_clear()

    client = TestClient(create_app())
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["auto_publish_enabled"] is False
    assert body["kill_switch"] is False
    assert body["publishing_allowed"] is False
