"""Deterministic quality gates — rules-based, outside the LLM (blueprint §9)."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

from backend.config import Settings, get_settings
from backend.schemas.quality import GateCheckResult, QualityGateResult

MAX_TWEET_CHARS = 280
URL_RE = re.compile(r"https?://[^\s<>\"')\]]+|javascript:[^\s<>\"']+|data:[^\s<>\"']+", re.I)
DISCLOSURE_MARKERS = (
    "affiliate",
    "commission",
    "i may earn",
    "partner link",
    "sponsored",
)


def _as_list_sources(metadata: dict[str, Any], payload: dict[str, Any]) -> list[dict[str, Any]]:
    sources = metadata.get("sources") or payload.get("sources") or []
    if not isinstance(sources, list):
        return []
    normalized: list[dict[str, Any]] = []
    for item in sources:
        if isinstance(item, dict):
            normalized.append(item)
        elif isinstance(item, str):
            normalized.append({"url": item})
    return normalized


def _extract_urls(*texts: str) -> list[str]:
    found: list[str] = []
    for text in texts:
        if not text:
            continue
        found.extend(URL_RE.findall(text))
    return found


def _url_scheme_ok(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme.lower() in {"http", "https"} and bool(parsed.netloc)


def _has_disclosure(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in DISCLOSURE_MARKERS)


def evaluate_quality_payload(
    payload: dict[str, Any],
    *,
    settings: Settings | None = None,
) -> QualityGateResult:
    """
    Evaluate a draft-like payload with deterministic rules.

    Works for in-memory orchestrator payloads and persisted ContentDraft fields
    (pass body/format/language/metadata/is_duplicate/status).
    """
    settings = settings or get_settings()
    score_min = int(settings.quality_score_min)
    metadata = payload.get("metadata") or payload.get("metadata_json") or {}
    if not isinstance(metadata, dict):
        metadata = {}

    body = str(payload.get("body") or "").strip()
    if not body:
        posts = payload.get("posts") or metadata.get("posts") or []
        if isinstance(posts, list) and posts:
            body = "\n\n".join(str(p) for p in posts).strip()
        elif payload.get("headline"):
            body = str(payload.get("headline")).strip()

    fmt = str(payload.get("format") or metadata.get("format") or "tweet")
    language = str(payload.get("language") or "en").lower()
    is_duplicate = bool(payload.get("is_duplicate", False))
    status = str(payload.get("status") or "draft")
    affiliate_candidate = bool(
        payload.get("affiliate_candidate")
        or metadata.get("affiliate_candidate")
        or settings.affiliate_enabled
    )
    disclosure = str(
        payload.get("affiliate_disclosure") or metadata.get("affiliate_disclosure") or ""
    )
    sources = _as_list_sources(metadata, payload)
    posts = payload.get("posts") or metadata.get("posts") or []
    if not isinstance(posts, list):
        posts = []

    checks: list[GateCheckResult] = []
    issues: list[str] = []
    required: list[str] = []
    score = 100

    # 1) Non-empty body
    nonempty = bool(body)
    checks.append(
        GateCheckResult(
            name="body_nonempty",
            passed=nonempty,
            mandatory=True,
            detail="body present" if nonempty else "empty body",
        )
    )
    if not nonempty:
        issues.append("empty body")
        required.append("Provide non-empty English post body")

    # 2) Language
    lang_ok = language == "en"
    checks.append(
        GateCheckResult(
            name="language_english",
            passed=lang_ok,
            mandatory=True,
            detail=f"language={language}",
        )
    )
    if not lang_ok:
        issues.append("language must be English (en)")
        required.append("Set language to en")

    # 3) Character limits
    oversize = False
    if fmt in {"tweet", "short_post"} and len(posts) <= 1 and len(body) > MAX_TWEET_CHARS:
        oversize = True
    for post in posts:
        if len(str(post)) > MAX_TWEET_CHARS:
            oversize = True
            break
    checks.append(
        GateCheckResult(
            name="character_limit",
            passed=not oversize,
            mandatory=True,
            detail=f"max={MAX_TWEET_CHARS} body_len={len(body)}",
        )
    )
    if oversize:
        issues.append(f"exceeds {MAX_TWEET_CHARS} character limit")
        required.append(f"Shorten posts to ≤{MAX_TWEET_CHARS} characters")

    # 4) Source references
    source_urls = [
        str(s.get("url") or "").strip() for s in sources if str(s.get("url") or "").strip()
    ]
    has_sources = len(source_urls) > 0
    checks.append(
        GateCheckResult(
            name="source_references",
            passed=has_sources,
            mandatory=True,
            detail=f"sources={len(source_urls)}",
        )
    )
    if not has_sources:
        issues.append("missing source references")
        required.append("Attach at least one source URL")

    # 5) Duplicate
    dup_ok = not is_duplicate
    checks.append(
        GateCheckResult(
            name="duplicate",
            passed=dup_ok,
            mandatory=True,
            detail="duplicate flagged" if is_duplicate else "not duplicate",
        )
    )
    if is_duplicate:
        issues.append("duplicate content")
        required.append("Rewrite to remove near-duplicate content")

    # 6) URL scheme / safety
    urls = list(source_urls)
    urls.extend(_extract_urls(body, disclosure, *[str(p) for p in posts]))
    bad_urls = [u for u in urls if not _url_scheme_ok(u)]
    url_ok = len(bad_urls) == 0
    checks.append(
        GateCheckResult(
            name="url_safety",
            passed=url_ok,
            mandatory=True,
            detail="ok" if url_ok else f"unsafe={bad_urls[:3]}",
        )
    )
    if not url_ok:
        issues.append("unsafe or invalid URL scheme")
        required.append("Use only http/https URLs")

    # 7) Affiliate disclosure when candidate
    disclosure_ok = True
    if affiliate_candidate:
        disclosure_ok = bool(disclosure.strip()) and _has_disclosure(
            f"{disclosure}\n{body}"
        )
    checks.append(
        GateCheckResult(
            name="affiliate_disclosure",
            passed=disclosure_ok,
            mandatory=True,
            detail=(
                "not_required"
                if not affiliate_candidate
                else ("present" if disclosure_ok else "missing")
            ),
        )
    )
    if affiliate_candidate and not disclosure_ok:
        issues.append("affiliate disclosure required")
        required.append("Add clear affiliate disclosure near the recommendation")

    # 8) Status transition eligibility (soft — rejected duplicates blocked hard)
    status_blocked = status in {"rejected", "duplicate", "published"}
    status_ok = not status_blocked
    checks.append(
        GateCheckResult(
            name="status_eligible",
            passed=status_ok,
            mandatory=True,
            detail=f"status={status}",
        )
    )
    if not status_ok:
        issues.append(f"status '{status}' cannot be approved")
        required.append("Use a draft/needs_review version")

    # Soft readability heuristic (non-mandatory): very short posts lose points
    soft_ok = len(body) >= 40
    if not soft_ok:
        score -= 10
        issues.append("body shorter than preferred minimum")
    checks.append(
        GateCheckResult(
            name="readability_length",
            passed=soft_ok,
            mandatory=False,
            detail=f"body_len={len(body)}",
            weight=10,
        )
    )

    mandatory_failed = [c for c in checks if c.mandatory and not c.passed]
    for failed in mandatory_failed:
        score -= 20
    score = max(0, min(100, score))

    compliance_passed = len(mandatory_failed) == 0
    if not compliance_passed:
        decision = "REJECTED"
        passed = False
    elif score < score_min:
        decision = "NEEDS_REVIEW"
        passed = False
        required.append(f"Raise quality score to ≥{score_min}")
    else:
        decision = "APPROVED"
        passed = True

    return QualityGateResult(
        decision=decision,
        passed=passed,
        score=score,
        score_min=score_min,
        checks=checks,
        issues=issues,
        required_changes=required,
        compliance_passed=compliance_passed,
    )


def draft_to_quality_payload(draft: Any) -> dict[str, Any]:
    """Normalize a ContentDraft ORM object (or similar) into gate payload."""
    metadata = getattr(draft, "metadata_json", None) or {}
    return {
        "body": getattr(draft, "body", "") or "",
        "format": getattr(draft, "format", "tweet"),
        "language": getattr(draft, "language", "en"),
        "status": getattr(draft, "status", "draft"),
        "is_duplicate": bool(getattr(draft, "is_duplicate", False)),
        "metadata": metadata if isinstance(metadata, dict) else {},
        "affiliate_candidate": bool(
            (metadata or {}).get("affiliate_candidate") if isinstance(metadata, dict) else False
        ),
        "affiliate_disclosure": (
            (metadata or {}).get("affiliate_disclosure", "")
            if isinstance(metadata, dict)
            else ""
        ),
        "sources": (metadata or {}).get("sources", []) if isinstance(metadata, dict) else [],
        "posts": (metadata or {}).get("posts", []) if isinstance(metadata, dict) else [],
    }
