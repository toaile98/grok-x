"""Quality Agent orchestration + quality_checks persistence."""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agents.base import AgentResult
from backend.agents.quality_agent import QualityAgent
from backend.config import get_settings
from backend.models import AffiliateProduct, ContentDraft, QualityCheck
from backend.schemas.quality import QualityCheckRead, QualityGateResult
from backend.services.agent_runs import persist_agent_invocation
from backend.services.audit import write_audit_log
from backend.services.quality_gates import draft_to_quality_payload, evaluate_quality_payload


def _catalog_affiliate_urls(session: Session) -> list[str]:
    rows = list(session.scalars(select(AffiliateProduct)))
    return [r.url for r in rows if (r.url or "").strip()]


def list_quality_checks(
    session: Session,
    *,
    content_draft_id: UUID | None = None,
    limit: int = 50,
) -> list[QualityCheck]:
    stmt = select(QualityCheck).order_by(QualityCheck.created_at.desc()).limit(limit)
    if content_draft_id is not None:
        stmt = stmt.where(QualityCheck.content_draft_id == content_draft_id)
    return list(session.scalars(stmt))


def get_latest_quality_check(session: Session, content_draft_id: UUID) -> QualityCheck | None:
    return session.scalars(
        select(QualityCheck)
        .where(QualityCheck.content_draft_id == content_draft_id)
        .order_by(QualityCheck.created_at.desc())
        .limit(1)
    ).first()


def persist_quality_check(
    session: Session,
    draft: ContentDraft,
    gate: QualityGateResult,
    *,
    notes: str | None = None,
) -> QualityCheck:
    row = QualityCheck(
        content_draft_id=draft.id,
        passed=gate.passed,
        score=gate.score,
        decision=gate.decision,
        checks=gate.checks_map(),
        notes=notes,
    )
    session.add(row)

    # Status transitions driven by deterministic decision.
    if gate.decision == "APPROVED":
        draft.status = "approved"
    elif gate.decision == "NEEDS_REVIEW":
        draft.status = "needs_review"
    else:
        draft.status = "rejected"
    session.add(draft)
    session.flush()
    return row


async def run_quality_on_draft(
    session: Session,
    draft_id: UUID,
    *,
    persist_run: bool = True,
    actor: str = "system",
    agent: QualityAgent | None = None,
) -> tuple[QualityGateResult, QualityCheck, UUID | None]:
    draft = session.get(ContentDraft, draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="content draft not found")

    settings = get_settings()
    payload = draft_to_quality_payload(draft)
    known_urls = _catalog_affiliate_urls(session)
    # Evaluate with catalog URL awareness so disclosure cannot be bypassed.
    gate = evaluate_quality_payload(
        payload, settings=settings, known_affiliate_urls=known_urls
    )
    agent = agent or QualityAgent(settings=settings)
    # Persist agent_run using deterministic gate result (LLM cannot override).
    result = AgentResult(
        success=True,
        agent_name=agent.name,
        data=gate.model_dump(),
    )
    check = persist_quality_check(session, draft, gate)

    run_id: UUID | None = None
    if persist_run:
        run = persist_agent_invocation(
            session,
            agent_name=agent.name,
            input_payload={"content_draft_id": str(draft.id), **payload},
            result=result,
            agent_type=agent.agent_type,
        )
        run_id = run.id

    write_audit_log(
        session,
        action="quality.check",
        actor=actor,
        entity_type="content_draft",
        entity_id=draft.id,
        details={
            "quality_check_id": str(check.id),
            "decision": gate.decision,
            "passed": gate.passed,
            "score": gate.score,
            "issues": gate.issues,
        },
    )
    return gate, check, run_id


def to_quality_check_read(row: QualityCheck) -> QualityCheckRead:
    return QualityCheckRead(
        id=row.id,
        content_draft_id=row.content_draft_id,
        passed=row.passed,
        score=row.score,
        decision=getattr(row, "decision", None)
        or (row.checks or {}).get("decision")
        or ("APPROVED" if row.passed else "REJECTED"),
        checks=row.checks or {},
        notes=row.notes,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def evaluate_draft_sync(draft: ContentDraft) -> QualityGateResult:
    """Synchronous helper for tests / services without agent wrapper."""
    return evaluate_quality_payload(draft_to_quality_payload(draft), settings=get_settings())


def agent_result_from_gate(gate: QualityGateResult) -> AgentResult:
    return AgentResult(
        success=True,
        agent_name="quality",
        data=gate.model_dump(),
    )
