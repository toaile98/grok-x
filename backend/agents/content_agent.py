"""Content Creator Agent — bilingual draft generation from research."""

from __future__ import annotations

import json
import re
from typing import Any

from backend.agents.base import AgentContext, AgentResult, BaseAgent
from backend.integrations.grok_client import GrokClient
from backend.prompts.content import CONTENT_SYSTEM_PROMPT, build_content_user_prompt
from backend.schemas.content import ContentAgentOutput
from backend.services.topics import SUPPORTED_LANGUAGES, resolve_selection_for_topic_string
from backend.services.tweet_compose import MAX_TWEET_CHARS, compose_tweet, collapse_whitespace


def _normalize_language(value: Any) -> str:
    lang = str(value or "").strip().lower()
    return lang if lang in SUPPORTED_LANGUAGES else "en"


def _payload_language(payload: dict[str, Any]) -> str:
    if payload.get("language"):
        return _normalize_language(payload.get("language"))
    evidence = payload.get("evidence")
    if isinstance(evidence, dict) and evidence.get("language"):
        return _normalize_language(evidence.get("language"))
    return "en"


def _local_content(payload: dict[str, Any]) -> ContentAgentOutput:
    topic = str(payload.get("topic") or "AI tooling").strip()
    summary = str(payload.get("summary") or "").strip()
    sources = payload.get("sources") or []
    evidence = payload.get("evidence") if isinstance(payload.get("evidence"), dict) else {}
    language = _payload_language(payload)

    selection = resolve_selection_for_topic_string(topic, language=language)
    if selection is not None:
        language = selection.language
        copy = selection.copy
        hook = copy.hook
        insight = copy.insight
        cta = copy.cta
        visual = (
            "Clean product UI or workflow diagram — no fake screenshots."
            if language == "en"
            else "UI sản phẩm sạch hoặc sơ đồ workflow — không ảnh chụp giả."
        )
    else:
        angle = str(evidence.get("content_angle") or "").strip()
        hook = collapse_whitespace(
            str(evidence.get("hook") or angle or "").strip()
            or (
                f"A practical take on {topic}"
                if language == "en"
                else f"Góc thực dụng về {topic}"
            )
        )
        insight = collapse_whitespace(
            str(evidence.get("insight") or "").strip()
            or summary
            or (
                "Focus on verified capabilities, clear caveats, and primary sources."
                if language == "en"
                else "Tập trung khả năng đã xác minh, lưu ý rõ, và nguồn gốc."
            )
        )
        cta = collapse_whitespace(
            str(evidence.get("cta") or "").strip()
            or (
                "What are you evaluating next?"
                if language == "en"
                else "Bạn đang đánh giá điều gì tiếp theo?"
            )
        )
        visual = (
            "Clean diagram or product UI still — no fake screenshots."
            if language == "en"
            else "Sơ đồ sạch hoặc UI sản phẩm — không ảnh chụp giả."
        )

    body = compose_tweet(hook, insight, cta, limit=MAX_TWEET_CHARS)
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
        headline=compose_tweet(hook, "", "", limit=120) or hook[:120],
        posts=[body],
        sources=source_refs,
        affiliate_candidate=False,
        affiliate_disclosure="",
        visual_brief=visual,
        call_to_action=cta,
        format="tweet",
        language=language,
        body=body,
        # Extra fields are ignored by the schema unless we put them in metadata later;
        # stash topic metadata via model_dump extras through posts/sources only.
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
        language = _payload_language(payload)
        payload["language"] = language

        if not self.grok.is_configured or not self.grok.live_calls_enabled:
            output = _local_content(payload)
            return AgentResult(success=True, agent_name=self.name, data=output.model_dump())

        completion = await self.grok.complete(
            build_content_user_prompt(payload, language=language),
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
            output.language = _normalize_language(parsed.get("language") or language)
            if not output.posts and output.body:
                output.posts = [output.body]
            # Ensure CTA survives oversize model replies.
            if len(output.body) > MAX_TWEET_CHARS:
                cta = collapse_whitespace(output.call_to_action or "")
                if cta and cta in output.body:
                    prefix = output.body[: output.body.rfind(cta)].strip()
                    output.body = compose_tweet(prefix, "", cta, limit=MAX_TWEET_CHARS)
                    output.posts = [output.body]
                else:
                    output.body = compose_tweet(output.body, "", cta, limit=MAX_TWEET_CHARS)
                    output.posts = [output.body]
            return AgentResult(success=True, agent_name=self.name, data=output.model_dump())
        except Exception as exc:  # noqa: BLE001
            output = _local_content(payload)
            data = output.model_dump()
            data["model_parse_error"] = str(exc)
            return AgentResult(success=True, agent_name=self.name, data=data)
