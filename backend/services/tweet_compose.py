"""Compose publishable-looking short posts with safe 280-char trimming."""

from __future__ import annotations

import re

MAX_TWEET_CHARS = 280
TARGET_TWEET_CHARS = 260

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


def collapse_whitespace(text: str) -> str:
    return " ".join(text.split()).strip()


def _trim_at_word_boundary(text: str, limit: int) -> str:
    text = collapse_whitespace(text)
    if len(text) <= limit:
        return text
    if limit <= 1:
        return text[:limit]
    cut = text[:limit].rstrip()
    # Prefer last whitespace so we never chop mid-word.
    space = cut.rfind(" ")
    if space >= max(8, limit // 4):
        cut = cut[:space].rstrip(" ,;:-")
    else:
        cut = cut.rstrip(" ,;:-")
    return cut


def trim_preserving_suffix(
    prefix: str,
    suffix: str,
    *,
    limit: int = MAX_TWEET_CHARS,
) -> str:
    """
    Keep ``suffix`` (typically a full CTA) intact.

    Shortens ``prefix`` at a sentence or word boundary when needed.
    Never returns a body that chops the CTA mid-sentence.
    """
    prefix = collapse_whitespace(prefix)
    suffix = collapse_whitespace(suffix)
    if not suffix:
        return _trim_at_word_boundary(prefix, limit)
    if not prefix:
        return _trim_at_word_boundary(suffix, limit)

    joiner = " "
    full = f"{prefix}{joiner}{suffix}"
    if len(full) <= limit:
        return full

    budget = limit - len(suffix) - len(joiner)
    if budget < 12:
        # Not enough room for a meaningful prefix — return a shorter suffix-only body.
        return _trim_at_word_boundary(suffix, limit)

    shortened = _trim_at_word_boundary(prefix, budget)
    # Prefer ending on a sentence boundary inside the budget.
    parts = _SENTENCE_END.split(prefix)
    if len(parts) > 1:
        rebuilt = ""
        for part in parts:
            candidate = part if not rebuilt else f"{rebuilt} {part}"
            candidate = collapse_whitespace(candidate)
            if len(candidate) <= budget:
                rebuilt = candidate
            else:
                break
        if rebuilt and len(rebuilt) >= 12:
            shortened = rebuilt.rstrip(" ,;:-")

    return collapse_whitespace(f"{shortened}{joiner}{suffix}")


def compose_tweet(
    hook: str,
    insight: str,
    cta: str,
    *,
    limit: int = MAX_TWEET_CHARS,
    target: int = TARGET_TWEET_CHARS,
) -> str:
    """
    Build hook + insight + CTA under the character limit.

    Prefers a complete CTA. Tries shorter insight variants before hard trimming.
    """
    hook = collapse_whitespace(hook)
    insight = collapse_whitespace(insight)
    cta = collapse_whitespace(cta)

    variants: list[str] = []
    if hook and insight and cta:
        variants.append(f"{hook} {insight} {cta}")
    if hook and cta:
        variants.append(f"{hook} {cta}")
    if insight and cta:
        variants.append(f"{insight} {cta}")
    if hook and insight:
        variants.append(f"{hook} {insight}")
    for piece in (cta, hook, insight):
        if piece:
            variants.append(piece)

    # Prefer variants that already fit the softer target.
    for body in variants:
        if len(body) <= target:
            return body
    for body in variants:
        if len(body) <= limit:
            return body

    # Smart trim: keep CTA, shorten the rest.
    if cta:
        prefix_parts = [p for p in (hook, insight) if p]
        prefix = " ".join(prefix_parts)
        return trim_preserving_suffix(prefix, cta, limit=limit)

    return _trim_at_word_boundary(variants[0], limit) if variants else ""
