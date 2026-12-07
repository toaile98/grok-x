"""Unit tests for hash + similarity duplicate detection."""

from backend.services.duplicates import check_duplicate, compute_body_hash, text_similarity
from backend.models import ContentDraft
from backend.services.duplicates import normalize_text


def test_normalize_and_hash_stable() -> None:
    a = compute_body_hash("Hello   World")
    b = compute_body_hash("hello world")
    assert a == b
    assert normalize_text("  X\nY  ") == "x y"


def test_similarity_threshold(db_session) -> None:
    draft = ContentDraft(
        content_key="sim-key",
        version=1,
        format="tweet",
        body="Practical guide to AI agent evaluation harnesses for builders.",
        language="en",
        status="draft",
        body_hash=compute_body_hash("Practical guide to AI agent evaluation harnesses for builders."),
        is_duplicate=False,
        metadata_json={},
    )
    db_session.add(draft)
    db_session.commit()

    exact = check_duplicate(
        db_session,
        "Practical guide to AI agent evaluation harnesses for builders.",
    )
    assert exact.is_duplicate
    assert exact.match_type == "exact_hash"

    similar = check_duplicate(
        db_session,
        "Practical guide to AI agent evaluation harnesses for builders!",
        threshold=0.9,
    )
    assert similar.is_duplicate
    assert similar.match_type in {"exact_hash", "similar"}
    assert text_similarity(
        "Practical guide to AI agent evaluation harnesses for builders.",
        "Practical guide to AI agent evaluation harnesses for builders!",
    ) >= 0.9

    different = check_duplicate(db_session, "Totally unrelated cooking recipe for pho noodles.")
    assert different.is_duplicate is False
