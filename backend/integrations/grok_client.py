"""xAI Grok client — live calls opt-in; default remains stubbed."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.config import Settings, get_settings


@dataclass
class GrokCompletion:
    """Completion payload from stub or live client."""

    content: str
    model: str
    raw: dict[str, Any]


class GrokClient:
    """
    Thin wrapper around the xAI API.

    Phase 2: still refuses live network I/O unless XAI_LIVE_CALLS=true AND a key
    is configured. Research/Content agents fall back to local structured generators.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @property
    def is_configured(self) -> bool:
        return bool(self.settings.xai_api_key)

    @property
    def live_calls_enabled(self) -> bool:
        return bool(getattr(self.settings, "xai_live_calls", False))

    async def complete(self, prompt: str, **kwargs: Any) -> GrokCompletion:
        system = kwargs.get("system")
        if not self.is_configured or not self.live_calls_enabled:
            return GrokCompletion(
                content="[stub] XAI live calls disabled — no API call made",
                model=self.settings.xai_model,
                raw={
                    "stub": True,
                    "configured": self.is_configured,
                    "live_calls": self.live_calls_enabled,
                    "system_preview": (system or "")[:80],
                    "prompt_preview": prompt[:80],
                },
            )
        # Live HTTP path reserved for a later phase once credentials + policy allow.
        return GrokCompletion(
            content="[stub] Live Grok HTTP path not implemented yet",
            model=self.settings.xai_model,
            raw={"stub": True, "configured": True, "live_calls": True, "implemented": False},
        )
