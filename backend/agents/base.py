"""Shared agent interfaces — Phase 1 placeholders."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AgentContext:
    """Input context passed into an agent run."""

    payload: dict[str, Any] = field(default_factory=dict)
    run_id: str | None = None


@dataclass
class AgentResult:
    """Structured result from an agent (persisted later via agent_runs)."""

    success: bool
    data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    agent_name: str = ""


class BaseAgent(ABC):
    """Abstract agent contract used by the orchestrator."""

    name: str = "base"
    agent_type: str = "base"

    @abstractmethod
    async def run(self, context: AgentContext) -> AgentResult:
        """Execute one agent turn. Publishing side effects remain out of scope."""
