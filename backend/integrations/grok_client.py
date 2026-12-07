"""xAI Grok client stub — no real API calls in Phase 1."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.config import Settings, get_settings


@dataclass
class GrokCompletion:
    """Placeholder completion payload."""

    content: str
    model: str
    raw: dict[str, Any]


class GrokClient:
    """
    Thin wrapper around the xAI API.

    Phase 1: does not perform network I/O. Callers must not rely on live output.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @property
    def is_configured(self) -> bool:
        return bool(self.settings.xai_api_key)

    async def complete(self, prompt: str, **_: Any) -> GrokCompletion:
        if not self.is_configured:
            return GrokCompletion(
                content="[stub] XAI_API_KEY not configured — no API call made",
                model=self.settings.xai_model,
                raw={"stub": True, "configured": False},
            )
        # Even with a key present, Phase 1 scaffold refuses live calls.
        return GrokCompletion(
            content="[stub] Live Grok calls disabled in Phase 1 scaffold",
            model=self.settings.xai_model,
            raw={"stub": True, "configured": True, "live_calls": False, "prompt_preview": prompt[:80]},
        )
