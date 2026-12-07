"""Content Creator Agent — English draft generation from research."""

from __future__ import annotations

import json
import re
from typing import Any

from backend.agents.base import AgentContext, AgentResult, BaseAgent
from backend.integrations.grok_client import GrokClient
from backend.prompts.content import CONTENT_SYSTEM_PROMPT, build_content_user_prompt
from backend.schemas.content import ContentAgentOutput

MAX_TWEET_CHARS = 280


def _trim_tweet(text: str, limit: int = MAX_TWEET_CHARS) -> str:
    text = " ".join(text.split()).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _local_content(payload: dict[str, Any]) -> ContentAgentOutput:
    topic = str(payload.get("topic") or "AI tooling").strip()
    summary = str(payload.get("summary") or "").strip()
    sources = payload.get("sources") or []
    evidence = payload.get("evidence") or {}
    angle = ""
    if isinstance(evidence, dict):
        angle = str(evidence.get("content_angle") or "").strip()

    hook = angle or f"A practical take on {topic}"
    body = _trim_tweet(
        f"{hook}. "
        f"{summary or 'Focus on verified capabilities, clear caveats, and primary sources.'} "
        f"What are you evaluating next?"
    )
    source_refs: list[dict[str, Any]] = []
    for src in sources:
        if isinstance(src, dict) and src.get("url"):
            source_refs.append(
                {
                    "url": src["url"],
                    "title": src.get("title") or "",
                }
            )

    return ContentAgentOutput(
        post_type="short_post",
        headline=_trim_tweet(hook, 120),
        posts=[body],
        sources=source_refs,
        affiliate_candidate=False,
        affiliate_disclosure="",
        visual_brief="Clean diagram or product UI still — no fake screenshots.",
        call_to_action="Reply with the constraint you are optimizing for.",
        format="tweet",
        language="en",
        body=body,
    )


def _parse_model_json(raw: str) -> dict[str, Any] | None:
    text = raw.strip()
    if not text:
        return None
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None


class ContentAgent(BaseAgent):
    name = "content"
    agent_type = "content"

    def __init__(self, grok: GrokClient | None = None) -> None:
        self.grok = grok or GrokClient()

    async def run(self, context: AgentContext) -> AgentResult:
        payload = dict(context.payload)
        if not self.grok.is_configured or not self.grok.live_calls_enabled:
            output = _local_content(payload)
            return AgentResult(success=True, agent_name=self.name, data=output.model_dump())

        completion = await self.grok.complete(
            build_content_user_prompt(payload),
            system=CONTENT_SYSTEM_PROMPT,
        )
        parsed = _parse_model_json(completion.content)
        if parsed is None:
            output = _local_content(payload)
            data = output.model_dump()
            data["model_fallback"] = True
            return AgentResult(success=True, agent_name=self.name, data=data)

        try:
            output = ContentAgentOutput.model_validate(parsed)
            if not output.body:
                output.body = output.composed_body()
            output.language = "en"
            if not output.posts and output.body:
                output.posts = [output.body]
            return AgentResult(success=True, agent_name=self.name, data=output.model_dump())
        except Exception as exc:  # noqa: BLE001
            output = _local_content(payload)
            data = output.model_dump()
            data["model_parse_error"] = str(exc)
            return AgentResult(success=True, agent_name=self.name, data=data)
