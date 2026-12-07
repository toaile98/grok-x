"""Ensure agent registry rows exist for pipeline persistence."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Agent

DEFAULT_AGENTS: tuple[tuple[str, str], ...] = (
    ("research", "research"),
    ("content", "content"),
    ("quality", "quality"),
    ("publisher", "publisher"),
    ("monetization", "monetization"),
)


def ensure_agent(session: Session, name: str, agent_type: str | None = None) -> Agent:
    existing = session.scalars(select(Agent).where(Agent.name == name)).first()
    if existing is not None:
        return existing
    agent = Agent(
        name=name,
        agent_type=agent_type or name,
        enabled=True,
        prompt_version="v1",
        config={},
    )
    session.add(agent)
    session.flush()
    return agent


def ensure_default_agents(session: Session) -> dict[str, Agent]:
    return {name: ensure_agent(session, name, agent_type) for name, agent_type in DEFAULT_AGENTS}
