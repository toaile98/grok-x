"""Deterministic quality gates — rules-based, outside the LLM (blueprint §9)."""

from __future__ import annotations

from typing import Any

from backend.config import Settings, get_settings
from backend.schemas.quality import GateCheckResult, QualityGateResult
from backend.services.disclosure import (
    affiliate_candidate_from_payload,
    disclosure_present,
    disclosure_text_from_payload,
    extract_urls,
    url_scheme_ok,
)
from backend.services.topics import SUPPORTED_LANGUAGES

MAX_TWEET_CHARS = 280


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


def evaluate_quality_payload(
    payload: dict[str, Any],
    *,
    settings: Settings | None = None,
    known_affiliate_urls: list[str] | None = None,
) -> QualityGateResult:
    """
    Evaluate a draft-like payload with deterministic rules.

    Works for in-memory orchestrator payloads and persisted ContentDraft fields
    (pass body/format/language/metadata/is_duplicate/status).

    known_affiliate_urls: optional catalog URLs — if present in the body,
    the draft is treated as an affiliate candidate (disclosure required).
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
    disclosure = disclosure_text_from_payload(payload)
    sources = _as_list_sources(metadata, payload)
    posts = payload.get("posts") or metadata.get("posts") or []
    if not isinstance(posts, list):
        posts = []

    body_urls = extract_urls(body, disclosure, *[str(p) for p in posts])
    catalog_hits: list[str] = []
    if known_affiliate_urls:
        normalized_body = {u.strip().rstrip("/") for u in body_urls}
        for raw in known_affiliate_urls:
            candidate = (raw or "").strip().rstrip("/")
            if candidate and candidate in normalized_body:
                catalog_hits.append(raw)

    affiliate_candidate = (
        affiliate_candidate_from_payload(payload)
        or bool(catalog_hits)
        or (
            settings.affiliate_enabled
            and bool(payload.get("affiliate_links") or metadata.get("affiliate_links"))
        )
    )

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
        required.append("Provide non-empty post body")

    # 2) Language (Vietnamese or English)
    lang_ok = language in SUPPORTED_LANGUAGES
    checks.append(
        GateCheckResult(
            name="language_supported",
            passed=lang_ok,
            mandatory=True,
            detail=f"language={language}",
        )
    )
    if not lang_ok:
        issues.append("language must be Vietnamese (vi) or English (en)")
        required.append("Set language to vi or en")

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
    urls.extend(body_urls)
    bad_urls = [u for u in urls if not url_scheme_ok(u)]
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

    # 7) Affiliate disclosure when candidate (blocks publish via quality fail)
    disclosure_ok = True
    if affiliate_candidate:
        disclosure_ok = bool(disclosure.strip()) and disclosure_present(
            body=body, disclosure=disclosure
        )
    checks.append(
        GateCheckResult(
            name="affiliate_disclosure",
            passed=disclosure_ok,
            mandatory=True,
            detail=(
                "not_required"
                if not affiliate_candidate
                else (
                    "present"
                    if disclosure_ok
                    else ("missing;catalog_url_match" if catalog_hits else "missing")
                )
            ),
        )
    )
    if affiliate_candidate and not disclosure_ok:
        issues.append("affiliate disclosure required")
        required.append("Add clear affiliate disclosure near the recommendation")

    # 8) Status transition eligibility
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

    # Soft: truncated ellipsis endings look unfinished / mid-CTA cuts
    truncated = body.endswith("…") or body.endswith("...")
    checks.append(
        GateCheckResult(
            name="complete_ending",
            passed=not truncated,
            mandatory=False,
            detail="ends with ellipsis" if truncated else "complete ending",
            weight=5,
        )
    )
    if truncated:
        score -= 5
        issues.append("body ends with ellipsis; prefer a complete CTA")

    mandatory_failed = [c for c in checks if c.mandatory and not c.passed]
    for _failed in mandatory_failed:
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
        "affiliate_product_ids": (
            (metadata or {}).get("affiliate_product_ids", [])
            if isinstance(metadata, dict)
            else []
        ),
        "affiliate_links": (
            (metadata or {}).get("affiliate_links", []) if isinstance(metadata, dict) else []
        ),
        "sources": (metadata or {}).get("sources", []) if isinstance(metadata, dict) else [],
        "posts": (metadata or {}).get("posts", []) if isinstance(metadata, dict) else [],
    }
