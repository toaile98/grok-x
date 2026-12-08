"""Research → draft pipeline (no publish)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.schemas.content import ContentDraftRead
from backend.schemas.pipeline import PipelineRequest, PipelineResult
from backend.schemas.research import ResearchItemRead
from backend.services.content import create_draft_from_research
from backend.services.research import run_research


async def run_research_to_draft(session: Session, request: PipelineRequest) -> PipelineResult:
    settings = get_settings()
    output, _research_result, research_run_id, item = await run_research(
        session,
        request.topic,
        language=request.language,
        persist=request.persist,
    )

    result = PipelineResult(
        topic=request.topic,
        research_item=ResearchItemRead.model_validate(item) if item else None,
        research_run_id=research_run_id,
        recommendation=output.recommendation,
        auto_publish_enabled=settings.auto_publish_enabled,
        details={"research": output.model_dump(mode="json")},
    )

    if output.recommendation != "create":
        result.halted = True
        result.halt_reason = f"research recommendation={output.recommendation}"
        return result

    if item is None:
        result.halted = True
        result.halt_reason = "research item not persisted"
        return result

    try:
        content_output, _content_result, content_run_id, draft, duplicate = await create_draft_from_research(
            session,
            item,
            persist_run=request.persist,
            force=request.force_duplicate,
        )
    except Exception as exc:  # noqa: BLE001 — surface as halt for API callers
        # Re-raise HTTPException from duplicate detection
        from fastapi import HTTPException

        if isinstance(exc, HTTPException):
            raise
        result.halted = True
        result.halt_reason = str(exc)
        return result

    result.content_run_id = content_run_id
    result.duplicate = duplicate
    result.content_draft = ContentDraftRead.model_validate(draft) if draft else None
    result.details["content"] = content_output.model_dump(mode="json")
    if draft is not None and draft.is_duplicate and not request.force_duplicate:
        result.halted = True
        result.halt_reason = "duplicate draft"
    return result
