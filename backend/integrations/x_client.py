"""Official X API client — credentials from env only; fail closed without them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from backend.config import Settings, get_settings


class XClientError(Exception):
    """Raised for configuration or API failures (never includes secrets)."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class XTweetResult:
    post_id: str | None
    text: str
    raw: dict[str, Any]
    stub: bool = False


class XClient:
    """
    Thin Official X API v2 client.

    - Reads X_ACCESS_TOKEN (and optional client id/secret/refresh) from settings/env.
    - Never logs or returns credential values.
    - Without credentials: operations raise XClientError (safe failure).
    - Live HTTP only when credentials are present; callers must still enforce
      AUTO_PUBLISH_ENABLED / KILL_SWITCH before invoking.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @property
    def is_configured(self) -> bool:
        return bool(self.settings.x_access_token)

    @property
    def missing_credentials(self) -> list[str]:
        missing: list[str] = []
        if not self.settings.x_access_token:
            missing.append("X_ACCESS_TOKEN")
        return missing

    def require_configured(self) -> None:
        missing = self.missing_credentials
        if missing:
            raise XClientError(
                "X API credentials not configured: " + ", ".join(missing)
            )

    async def verify_credentials(self) -> dict[str, Any]:
        """GET /2/users/me — fails safely when credentials are absent."""
        self.require_configured()
        url = f"{self.settings.x_api_base_url.rstrip('/')}/users/me"
        async with httpx.AsyncClient(timeout=self.settings.x_timeout_seconds) as client:
            response = await client.get(
                url,
                headers=self._auth_headers(),
                params={"user.fields": "id,username,name"},
            )
        if response.status_code >= 400:
            raise XClientError(
                f"X credential verification failed (HTTP {response.status_code})",
                status_code=response.status_code,
            )
        data = response.json()
        return {"stub": False, "data": data.get("data") or data}

    async def create_tweet(self, text: str) -> XTweetResult:
        """POST /2/tweets — Official API pattern; requires access token."""
        body = (text or "").strip()
        if not body:
            raise XClientError("tweet text is empty")
        if len(body) > 280:
            raise XClientError("tweet text exceeds 280 characters")

        self.require_configured()
        url = f"{self.settings.x_api_base_url.rstrip('/')}/tweets"
        async with httpx.AsyncClient(timeout=self.settings.x_timeout_seconds) as client:
            response = await client.post(
                url,
                headers=self._auth_headers(),
                json={"text": body},
            )
        if response.status_code >= 400:
            raise XClientError(
                f"X create tweet failed (HTTP {response.status_code})",
                status_code=response.status_code,
            )
        payload = response.json()
        data = payload.get("data") or {}
        post_id = data.get("id")
        return XTweetResult(
            post_id=str(post_id) if post_id else None,
            text=body,
            raw={"data": data, "meta": {"http_status": response.status_code}},
            stub=False,
        )

    def _auth_headers(self) -> dict[str, str]:
        # Bearer user-context access token (OAuth 2.0 PKCE / app user token).
        return {
            "Authorization": f"Bearer {self.settings.x_access_token}",
            "Content-Type": "application/json",
        }
