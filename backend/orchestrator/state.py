"""Shared workflow state for the agent pipeline."""

from __future__ import annotations

from typing import Any, TypedDict


class WorkflowState(TypedDict, total=False):
    topic: str
    language: str
    research: dict[str, Any]
    draft: dict[str, Any]
    quality: dict[str, Any]
    publish: dict[str, Any]
    monetization: dict[str, Any]
    errors: list[str]
    halted: bool
