"""Affiliate disclosure helpers shared by content + quality paths."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

DISCLOSURE_MARKERS = (
    "affiliate",
    "commission",
    "i may earn",
    "partner link",
    "sponsored",
    "#ad",
    "#affiliate",
)

DEFAULT_DISCLOSURE = (
    "Affiliate link — I may earn a commission if you purchase through this link."
)

URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.I)

ELIGIBILITY_STATUSES = frozenset({"unverified", "unknown", "eligible", "ineligible"})


def normalize_eligibility(status: str | None, *, default: str = "unverified") -> str:
    value = (status or default).strip().lower()
    if value not in ELIGIBILITY_STATUSES:
        return default
    return value


def has_disclosure(text: str) -> bool:
    lowered = (text or "").lower()
    return any(marker in lowered for marker in DISCLOSURE_MARKERS)


def disclosure_present(*, body: str = "", disclosure: str = "") -> bool:
    return has_disclosure(f"{disclosure}\n{body}")


def extract_urls(*texts: str) -> list[str]:
    found: list[str] = []
    for text in texts:
        if not text:
            continue
        found.extend(URL_RE.findall(text))
    return found


def url_scheme_ok(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme.lower() in {"http", "https"} and bool(parsed.netloc)


def validate_http_url(url: str) -> tuple[bool, str]:
    cleaned = (url or "").strip()
    if not cleaned:
        return False, "URL is empty"
    if not url_scheme_ok(cleaned):
        return False, "URL must use http or https"
    return True, "ok"


def affiliate_candidate_from_payload(payload: dict[str, Any]) -> bool:
    metadata = payload.get("metadata") or payload.get("metadata_json") or {}
    if not isinstance(metadata, dict):
        metadata = {}
    if payload.get("affiliate_candidate") or metadata.get("affiliate_candidate"):
        return True
    product_ids = payload.get("affiliate_product_ids") or metadata.get("affiliate_product_ids")
    if isinstance(product_ids, list) and len(product_ids) > 0:
        return True
    return False


def disclosure_text_from_payload(payload: dict[str, Any]) -> str:
    metadata = payload.get("metadata") or payload.get("metadata_json") or {}
    if not isinstance(metadata, dict):
        metadata = {}
    return str(
        payload.get("affiliate_disclosure") or metadata.get("affiliate_disclosure") or ""
    )


def enforce_disclosure_for_content(
    *,
    body: str,
    metadata: dict[str, Any] | None = None,
    affiliate_enabled: bool = False,
) -> tuple[bool, str, dict[str, Any]]:
    """
    Content-path disclosure gate.

    Returns (ok, reason, normalized_metadata).
    When affiliate_candidate (or AFFILIATE_ENABLED with product ids) is set,
    clear disclosure must be present near the recommendation.
    """
    meta = dict(metadata or {})
    candidate = bool(meta.get("affiliate_candidate")) or bool(
        meta.get("affiliate_product_ids")
    )
    if affiliate_enabled and meta.get("affiliate_links"):
        candidate = True
    disclosure = str(meta.get("affiliate_disclosure") or "")

    if not candidate:
        return True, "disclosure_not_required", meta

    if not disclosure.strip():
        return False, "affiliate_disclosure required when affiliate_candidate is true", meta
    if not disclosure_present(body=body, disclosure=disclosure):
        return (
            False,
            "affiliate disclosure must clearly state the affiliate/commission relationship",
            meta,
        )

    # Reject unsafe URLs in disclosure, body, or explicit affiliate_links.
    link_candidates = list(extract_urls(body, disclosure))
    for raw in meta.get("affiliate_links") or []:
        link_candidates.append(str(raw))
    for url in link_candidates:
        ok, reason = validate_http_url(url)
        if not ok:
            return False, f"invalid affiliate URL: {reason}", meta

    meta["affiliate_candidate"] = True
    meta.setdefault("affiliate_disclosure", disclosure)
    return True, "ok", meta
