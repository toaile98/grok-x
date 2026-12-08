"""Content draft persistence, versioning, and Content Agent orchestration."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.agents.base import AgentContext, AgentResult
from backend.agents.content_agent import ContentAgent
from backend.config import get_settings
from backend.models import ContentDraft, ResearchItem
from backend.schemas.content import ContentAgentOutput, ContentDraftCreate, DuplicateCheckResult
from backend.services.agent_runs import persist_agent_invocation
from backend.services.disclosure import enforce_disclosure_for_content
from backend.services.duplicates import check_duplicate, compute_body_hash
from backend.services.research import slugify_topic

# Soft X limit used before publishing phase (blueprint: validate in code).
MAX_TWEET_CHARS = 280


def next_version(session: Session, content_key: str) -> int:
    current = session.scalar(
        select(func.max(ContentDraft.version)).where(ContentDraft.content_key == content_key)
    )
    return int(current or 0) + 1


def list_content_drafts(
    session: Session,
    *,
    content_key: str | None = None,
    status: str | None = None,
    limit: int = 50,
) -> list[ContentDraft]:
    stmt = select(ContentDraft).order_by(ContentDraft.created_at.desc()).limit(limit)
    if content_key:
        stmt = stmt.where(ContentDraft.content_key == content_key)
    if status:
        stmt = stmt.where(ContentDraft.status == status)
    return list(session.scalars(stmt))


def get_content_draft(session: Session, draft_id: UUID) -> ContentDraft | None:
    return session.get(ContentDraft, draft_id)


SUPPORTED_DRAFT_LANGUAGES = frozenset({"en", "vi"})


def validate_draft(output: ContentAgentOutput) -> None:
    body = output.composed_body()
    if not body:
        raise ValueError("content draft body is empty")
    if output.language.lower() not in SUPPORTED_DRAFT_LANGUAGES:
        raise ValueError("content language must be Vietnamese (vi) or English (en)")
    if output.format in {"tweet", "short_post"} and len(body) > MAX_TWEET_CHARS:
        # Threads may exceed a single tweet; short posts must fit.
        if len(output.posts) <= 1:
            raise ValueError(f"short post exceeds {MAX_TWEET_CHARS} characters")
    for post in output.posts:
        if len(post) > MAX_TWEET_CHARS:
            raise ValueError(f"thread post exceeds {MAX_TWEET_CHARS} characters")


# Back-compat alias for older imports/tests.
validate_english_draft = validate_draft


def create_draft(
    session: Session,
    payload: ContentDraftCreate,
    *,
    duplicate_threshold: float = 0.92,
) -> tuple[ContentDraft, DuplicateCheckResult]:
    settings = get_settings()
    disclosure_ok, disclosure_reason, normalized_meta = enforce_disclosure_for_content(
        body=payload.body,
        metadata=dict(payload.metadata),
        affiliate_enabled=settings.affiliate_enabled,
    )
    if not disclosure_ok:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "affiliate disclosure enforcement failed",
                "reason": disclosure_reason,
            },
        )

    duplicate = check_duplicate(session, payload.body, threshold=duplicate_threshold)
    if duplicate.is_duplicate and not payload.force:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "duplicate content detected",
                "duplicate": duplicate.model_dump(mode="json"),
            },
        )

    content_key = payload.content_key or f"draft-{compute_body_hash(payload.body)[:12]}"
    version = next_version(session, content_key)
    metadata = dict(normalized_meta)
    metadata["duplicate_check"] = duplicate.model_dump(mode="json")

    draft = ContentDraft(
        content_key=content_key,
        version=version,
        format=payload.format,
        body=payload.body,
        language=payload.language,
        status="duplicate" if duplicate.is_duplicate else "draft",
        research_item_id=payload.research_item_id,
        metadata_json=metadata,
        body_hash=duplicate.body_hash,
        is_duplicate=duplicate.is_duplicate,
    )
    session.add(draft)
    session.flush()
    return draft, duplicate


async def create_draft_from_research(
    session: Session,
    research_item: ResearchItem,
    *,
    persist_run: bool = True,
    force: bool = False,
    agent: ContentAgent | None = None,
) -> tuple[ContentAgentOutput, AgentResult, UUID | None, ContentDraft | None, DuplicateCheckResult | None]:
    agent = agent or ContentAgent()
    evidence = research_item.evidence if isinstance(research_item.evidence, dict) else {}
    language = str(evidence.get("language") or "en").strip().lower() or "en"
    topic_id = str(evidence.get("topic_id") or evidence.get("topic_slug") or "").strip()
    payload = {
        "topic": research_item.topic,
        "summary": research_item.summary,
        "sources": research_item.sources,
        "evidence": evidence,
        "language": language,
        "research_item_id": str(research_item.id),
    }
    result = await agent.run(AgentContext(payload=payload))
    if not result.success:
        run_id = None
        if persist_run:
            run = persist_agent_invocation(
                session,
                agent_name=agent.name,
                input_payload=payload,
                result=result,
                agent_type=agent.agent_type,
            )
            run_id = run.id
        raise ValueError(result.error or "content agent failed")

    output = ContentAgentOutput.model_validate(result.data)
    validate_draft(output)
    body = output.composed_body()

    run_id: UUID | None = None
    draft: ContentDraft | None = None
    duplicate: DuplicateCheckResult | None = None
    if persist_run:
        run = persist_agent_invocation(
            session,
            agent_name=agent.name,
            input_payload=payload,
            result=result,
            agent_type=agent.agent_type,
        )
        run_id = run.id
        content_key = (
            f"{topic_id}-{output.language}"
            if topic_id
            else slugify_topic(research_item.topic)
        )
        draft, duplicate = create_draft(
            session,
            ContentDraftCreate(
                research_item_id=research_item.id,
                content_key=content_key,
                format=output.format,
                body=body,
                language=output.language,
                metadata={
                    "post_type": output.post_type,
                    "headline": output.headline,
                    "posts": output.posts,
                    "sources": output.sources,
                    "affiliate_candidate": output.affiliate_candidate,
                    "affiliate_disclosure": output.affiliate_disclosure,
                    "visual_brief": output.visual_brief,
                    "call_to_action": output.call_to_action,
                    "content_run_id": str(run_id),
                    "topic_id": topic_id or None,
                    "language": output.language,
                    "pillar": evidence.get("pillar"),
                },
                force=force,
            ),
        )
    return output, result, run_id, draft, duplicate


def create_new_version(
    session: Session,
    content_key: str,
    *,
    body: str,
    format: str | None = None,
    metadata: dict[str, Any] | None = None,
    force: bool = False,
) -> tuple[ContentDraft, DuplicateCheckResult]:
    latest = session.scalars(
        select(ContentDraft)
        .where(ContentDraft.content_key == content_key)
        .order_by(ContentDraft.version.desc())
        .limit(1)
    ).first()
    if latest is None:
        raise HTTPException(status_code=404, detail=f"content_key not found: {content_key}")

    return create_draft(
        session,
        ContentDraftCreate(
            research_item_id=latest.research_item_id,
            content_key=content_key,
            format=format or latest.format,
            body=body,
            language=latest.language,
            metadata=metadata or {},
            force=force,
        ),
    )
