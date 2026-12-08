"""Curated AI/tech topic catalog and rotation for scheduled drafts."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import ContentDraft, ResearchItem

TOPICS_PATH = Path(__file__).resolve().parent.parent / "seed" / "ai_tech_topics.json"
SUPPORTED_LANGUAGES = frozenset({"en", "vi"})
RECENT_TOPIC_SCAN_LIMIT = 200


@dataclass(frozen=True)
class TopicCopy:
    title: str
    angle: str
    hook: str
    insight: str
    cta: str
    why_it_matters: str
    facts: tuple[str, ...]


@dataclass(frozen=True)
class TopicSelection:
    topic_id: str
    language: str
    pillar: str
    title: str
    copy: TopicCopy
    languages: tuple[str, ...]

    @property
    def content_key(self) -> str:
        return f"{self.topic_id}-{self.language}"


def _normalize_lang(value: str | None) -> str | None:
    if not value:
        return None
    lang = value.strip().lower()
    if lang in SUPPORTED_LANGUAGES:
        return lang
    return None


def _as_copy(raw: dict[str, Any]) -> TopicCopy:
    facts = raw.get("facts") or []
    if not isinstance(facts, list):
        facts = []
    return TopicCopy(
        title=str(raw.get("title") or "").strip(),
        angle=str(raw.get("angle") or "").strip(),
        hook=str(raw.get("hook") or "").strip(),
        insight=str(raw.get("insight") or "").strip(),
        cta=str(raw.get("cta") or "").strip(),
        why_it_matters=str(raw.get("why_it_matters") or "").strip(),
        facts=tuple(str(f).strip() for f in facts if str(f).strip()),
    )


@lru_cache
def load_topic_catalog(path: str | None = None) -> dict[str, Any]:
    catalog_path = Path(path) if path else TOPICS_PATH
    with catalog_path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict) or not isinstance(data.get("topics"), list):
        raise ValueError(f"invalid topic catalog: {catalog_path}")
    return data


def list_topics(path: str | None = None) -> list[dict[str, Any]]:
    return list(load_topic_catalog(path)["topics"])


def default_language_rotation(path: str | None = None) -> tuple[str, ...]:
    catalog = load_topic_catalog(path)
    raw = catalog.get("default_language_rotation") or ["vi", "en"]
    langs = tuple(lang for lang in (_normalize_lang(str(x)) for x in raw) if lang)
    return langs or ("vi", "en")


def get_topic_by_id(topic_id: str, path: str | None = None) -> dict[str, Any] | None:
    needle = topic_id.strip().lower()
    for topic in list_topics(path):
        if str(topic.get("id") or "").strip().lower() == needle:
            return topic
    return None


def resolve_topic_copy(
    topic: dict[str, Any],
    language: str,
) -> TopicCopy:
    lang = _normalize_lang(language) or "en"
    pack = topic.get(lang)
    if not isinstance(pack, dict):
        # Fall back to the other supported language if present.
        for candidate in ("en", "vi"):
            alt = topic.get(candidate)
            if isinstance(alt, dict):
                pack = alt
                break
    if not isinstance(pack, dict):
        raise ValueError(f"topic {topic.get('id')} missing copy for {lang}")
    return _as_copy(pack)


def topic_languages(topic: dict[str, Any]) -> tuple[str, ...]:
    raw = topic.get("languages") or []
    langs = tuple(lang for lang in (_normalize_lang(str(x)) for x in raw) if lang)
    if langs:
        return langs
    inferred = tuple(lang for lang in ("en", "vi") if isinstance(topic.get(lang), dict))
    return inferred or ("en",)


def match_topic_from_text(text: str, path: str | None = None) -> tuple[dict[str, Any], str] | None:
    """
    Match a free-form topic string to a catalog entry and language.

    Accepts content keys like ``rag-vs-fine-tuning-vi``, bare ids, or exact titles.
    """
    clean = " ".join((text or "").strip().split())
    if not clean:
        return None
    lower = clean.lower()

    for topic in list_topics(path):
        topic_id = str(topic.get("id") or "").strip()
        if not topic_id:
            continue
        tid = topic_id.lower()
        for lang in topic_languages(topic):
            if lower in {tid, f"{tid}-{lang}", f"{tid}_{lang}"}:
                return topic, lang
            pack = topic.get(lang)
            if isinstance(pack, dict):
                title = str(pack.get("title") or "").strip().lower()
                if title and title == lower:
                    return topic, lang
    return None


def _recent_topic_keys(session: Session | None) -> set[str]:
    """Return recent ``topic_id:language`` keys from drafts and research evidence."""
    used: set[str] = set()
    if session is None:
        return used

    draft_stmt = (
        select(ContentDraft)
        .order_by(ContentDraft.created_at.desc())
        .limit(RECENT_TOPIC_SCAN_LIMIT)
    )
    for draft in session.scalars(draft_stmt):
        meta = draft.metadata_json if isinstance(draft.metadata_json, dict) else {}
        topic_id = str(meta.get("topic_id") or "").strip().lower()
        language = _normalize_lang(str(meta.get("language") or draft.language or ""))
        if topic_id and language:
            used.add(f"{topic_id}:{language}")
        # content_key often encodes topic_id-language
        key = (draft.content_key or "").strip().lower()
        matched = match_topic_from_text(key)
        if matched:
            t, lang = matched
            used.add(f"{str(t.get('id')).lower()}:{lang}")

    research_stmt = (
        select(ResearchItem)
        .order_by(ResearchItem.created_at.desc())
        .limit(RECENT_TOPIC_SCAN_LIMIT)
    )
    for item in session.scalars(research_stmt):
        evidence = item.evidence if isinstance(item.evidence, dict) else {}
        topic_id = str(evidence.get("topic_id") or "").strip().lower()
        language = _normalize_lang(str(evidence.get("language") or ""))
        if topic_id and language:
            used.add(f"{topic_id}:{language}")
        matched = match_topic_from_text(item.topic or "")
        if matched:
            t, lang = matched
            used.add(f"{str(t.get('id')).lower()}:{lang}")
    return used


def _preferred_language(
    topic: dict[str, Any],
    *,
    forced_language: str | None,
    rotation: Sequence[str],
    tick_index: int,
    used_keys: set[str],
) -> str | None:
    available = list(topic_languages(topic))
    if not available:
        return None

    forced = _normalize_lang(forced_language)
    if forced and forced in available:
        return forced

    # Prefer unused language variants for this topic first.
    unused = [lang for lang in available if f"{str(topic.get('id')).lower()}:{lang}" not in used_keys]
    candidates = unused or available

    if len(candidates) == 1:
        return candidates[0]

    # Alternate using catalog rotation, then tick index.
    for lang in rotation:
        if lang in candidates:
            # Prefer rotation language that is still unused when possible.
            key = f"{str(topic.get('id')).lower()}:{lang}"
            if key not in used_keys:
                return lang
    return candidates[tick_index % len(candidates)]


def select_scheduled_topic(
    session: Session | None = None,
    *,
    language: str | None = None,
    exclude_topic_ids: Iterable[str] | None = None,
    tick_index: int | None = None,
    path: str | None = None,
) -> TopicSelection:
    """
    Pick the next curated AI/tech topic that has not been used recently.

    Rotation prefers unused ``topic_id:language`` pairs. When the catalog is
    exhausted, wraps around from the start (still deterministic by tick_index).
    """
    topics = list_topics(path)
    if not topics:
        raise ValueError("topic catalog is empty")

    used = _recent_topic_keys(session)
    excluded = {x.strip().lower() for x in (exclude_topic_ids or []) if x and x.strip()}
    rotation = default_language_rotation(path)
    index = tick_index if tick_index is not None else len(used)

    ordered: list[tuple[dict[str, Any], str]] = []
    for offset in range(len(topics)):
        topic = topics[(index + offset) % len(topics)]
        topic_id = str(topic.get("id") or "").strip()
        if not topic_id or topic_id.lower() in excluded:
            continue
        lang = _preferred_language(
            topic,
            forced_language=language,
            rotation=rotation,
            tick_index=index + offset,
            used_keys=used,
        )
        if not lang:
            continue
        key = f"{topic_id.lower()}:{lang}"
        ordered.append((topic, lang))
        if key not in used:
            copy = resolve_topic_copy(topic, lang)
            return TopicSelection(
                topic_id=topic_id,
                language=lang,
                pillar=str(topic.get("pillar") or "AI/tech"),
                title=copy.title,
                copy=copy,
                languages=topic_languages(topic),
            )

    # All combinations recently used — wrap deterministically.
    topic, lang = ordered[index % len(ordered)] if ordered else (
        topics[index % len(topics)],
        _preferred_language(
            topics[index % len(topics)],
            forced_language=language,
            rotation=rotation,
            tick_index=index,
            used_keys=set(),
        )
        or "en",
    )
    copy = resolve_topic_copy(topic, lang)
    topic_id = str(topic.get("id") or "").strip()
    return TopicSelection(
        topic_id=topic_id,
        language=lang,
        pillar=str(topic.get("pillar") or "AI/tech"),
        title=copy.title,
        copy=copy,
        languages=topic_languages(topic),
    )


def resolve_selection_for_topic_string(
    topic: str,
    *,
    language: str | None = None,
    path: str | None = None,
) -> TopicSelection | None:
    matched = match_topic_from_text(topic, path=path)
    if matched is None:
        return None
    entry, matched_lang = matched
    lang = _normalize_lang(language) or matched_lang
    if lang not in topic_languages(entry):
        lang = matched_lang
    copy = resolve_topic_copy(entry, lang)
    return TopicSelection(
        topic_id=str(entry.get("id") or "").strip(),
        language=lang,
        pillar=str(entry.get("pillar") or "AI/tech"),
        title=copy.title,
        copy=copy,
        languages=topic_languages(entry),
    )


def slugify_ascii(text: str, *, max_len: int = 96) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug or "topic")[:max_len]
