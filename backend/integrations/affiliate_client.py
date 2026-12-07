"""Affiliate network client — stub-first; live calls only with explicit credentials.

Required env vars for a live network connection (document only — leave empty offline):

- AFFILIATE_NETWORK_NAME
- AFFILIATE_NETWORK_API_KEY
- AFFILIATE_NETWORK_API_BASE_URL
- AFFILIATE_NETWORK_PUBLISHER_ID

Without AFFILIATE_NETWORK_API_KEY the client stays in stub mode and never invents
commission rates, conversions, or program eligibility for Vietnam.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.config import Settings, get_settings

REQUIRED_LIVE_ENV_VARS = (
    "AFFILIATE_NETWORK_NAME",
    "AFFILIATE_NETWORK_API_KEY",
    "AFFILIATE_NETWORK_API_BASE_URL",
    "AFFILIATE_NETWORK_PUBLISHER_ID",
)


class AffiliateClientError(Exception):
    """Configuration or stub-boundary errors (never includes secrets)."""


@dataclass
class AffiliateNetworkStatus:
    configured: bool
    stub: bool
    network_name: str
    missing_env_vars: list[str] = field(default_factory=list)
    note: str = ""


@dataclass
class AffiliateLookupResult:
    stub: bool
    programs: list[dict[str, Any]]
    note: str


class AffiliateClient:
    """
    Thin affiliate-network adapter.

    Offline-first: catalog CRUD lives in local DB services. This client only
    bridges an external network when credentials exist. Live HTTP is not
    implemented until a concrete network is chosen and credentials provided.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @property
    def is_configured(self) -> bool:
        return self.settings.affiliate_network_configured()

    @property
    def missing_credentials(self) -> list[str]:
        missing: list[str] = []
        if not self.settings.affiliate_network_api_key.strip():
            missing.append("AFFILIATE_NETWORK_API_KEY")
        if not self.settings.affiliate_network_api_base_url.strip():
            missing.append("AFFILIATE_NETWORK_API_BASE_URL")
        if not self.settings.affiliate_network_name.strip():
            missing.append("AFFILIATE_NETWORK_NAME")
        return missing

    def status(self) -> AffiliateNetworkStatus:
        missing = self.missing_credentials
        configured = self.is_configured
        return AffiliateNetworkStatus(
            configured=configured,
            stub=not configured,
            network_name=self.settings.affiliate_network_name or "",
            missing_env_vars=missing,
            note=(
                "Live affiliate network connected."
                if configured
                else (
                    "Affiliate network stub active — set "
                    + ", ".join(REQUIRED_LIVE_ENV_VARS)
                    + " to enable live program sync. "
                    "VN eligibility remains unverified until the user confirms."
                )
            ),
        )

    def list_programs(self) -> AffiliateLookupResult:
        """
        Discover affiliate programs.

        Without credentials: returns an empty stub list (no invented programs).
        With credentials: raises until a concrete network adapter is wired.
        """
        if not self.is_configured:
            return AffiliateLookupResult(
                stub=True,
                programs=[],
                note=(
                    "No live affiliate network credentials — returning empty stub list. "
                    "Do not invent commission rates or VN eligibility."
                ),
            )
        raise AffiliateClientError(
            "Live affiliate network adapter not implemented yet. "
            "Credentials are present but no concrete network client is wired; "
            "keep using local catalog stubs."
        )

    def fetch_commission_terms(self, program_id: str) -> dict[str, Any]:
        """Never invent commission terms — stub returns unknown."""
        _ = program_id
        if not self.is_configured:
            return {
                "stub": True,
                "commission_rate": None,
                "status": "unknown",
                "note": "Commission terms unavailable without a live network integration.",
            }
        raise AffiliateClientError(
            "Live commission lookup not implemented — do not invent rates."
        )
