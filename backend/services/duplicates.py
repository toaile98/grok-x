"""Duplicate detection via content hashes and similarity thresholds."""

from __future__ import annotations

import hashlib
import re
from difflib import SequenceMatcher
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import ContentDraft
from backend.schemas.content import DuplicateCheckResult

DEFAULT_SIMILARITY_THRESHOLD = 0.92
# Bound similarity scan to recent drafts to keep checks cheap.
SIMILARITY_SCAN_LIMIT = 100


def normalize_text(text: str) -> str:
    collapsed = re.sub(r"\s+", " ", text.strip().lower())
    return collapsed


def compute_body_hash(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


def text_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize_text(a), normalize_text(b)).ratio()


def check_duplicate(
    session: Session,
    body: str,
    *,
    threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    exclude_draft_id: UUID | None = None,
) -> DuplicateCheckResult:
    body_hash = compute_body_hash(body)

    hash_stmt = select(ContentDraft).where(ContentDraft.body_hash == body_hash)
    if exclude_draft_id is not None:
        hash_stmt = hash_stmt.where(ContentDraft.id != exclude_draft_id)
    exact = session.scalars(hash_stmt.limit(1)).first()
    if exact is not None:
        return DuplicateCheckResult(
            is_duplicate=True,
            match_type="exact_hash",
            similarity=1.0,
            matched_draft_id=exact.id,
            matched_content_key=exact.content_key,
            matched_version=exact.version,
            body_hash=body_hash,
        )

    recent_stmt = (
        select(ContentDraft)
        .order_by(ContentDraft.created_at.desc())
        .limit(SIMILARITY_SCAN_LIMIT)
    )
    for draft in session.scalars(recent_stmt):
        if exclude_draft_id is not None and draft.id == exclude_draft_id:
            continue
        score = text_similarity(body, draft.body)
        if score >= threshold:
            return DuplicateCheckResult(
                is_duplicate=True,
                match_type="similar",
                similarity=round(score, 4),
                matched_draft_id=draft.id,
                matched_content_key=draft.content_key,
                matched_version=draft.version,
                body_hash=body_hash,
            )

    return DuplicateCheckResult(is_duplicate=False, body_hash=body_hash)
