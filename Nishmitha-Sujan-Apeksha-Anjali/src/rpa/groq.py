"""Groq chat completions including search tools, JSON output and usage."""

import json
import time
from typing import Any

import httpx

from .llm import LLMError, LLMNotConfigured, Reply, ToolCall, cost
from .models import Usage

BASE = "https://api.groq.com/openai/v1"


def _messages(system: str, schema: dict[str, Any], messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    instructions = system + "\nUse tools when needed. Return final JSON matching this schema:\n" + json.dumps(schema)
    out: list[dict[str, Any]] = [{"role": "system", "content": instructions}]
    for m in messages:
        value = m["content"]
        if m["role"] == "assistant" and isinstance(value, dict):
            out.append(value)
        elif isinstance(value, list):
            for block in value:
                out.append({"role": "tool", "tool_call_id": block["tool_use_id"], "content": block["content"]})
        else:
            out.append(m)
    return out


class Groq:
    def __init__(self, model: str, key: str, *, max_tokens: int, timeout_s: float):
        self.model, self._key = model, key
        self.max_tokens, self.timeout = max_tokens, timeout_s

    def call(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        schema: dict[str, Any],
        effort: str,
        tools: list[dict[str, Any]] | None = None,
        allow_tools: bool = True,
    ) -> Reply:
        if not self._key:
            raise LLMNotConfigured("set GROQ_API_KEY")
        start = time.monotonic()
        body: dict[str, Any] = {
            "model": self.model,
            "messages": _messages(system, schema, messages),
            "temperature": 0.1,
            "max_completion_tokens": min(self.max_tokens, 8192),
        }
        if tools and allow_tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]},
                }
                for t in tools
            ]
            body["tool_choice"] = "auto"
        else:
            body["response_format"] = {"type": "json_object"}
        try:
            response = httpx.post(
                BASE + "/chat/completions",
                headers={"Authorization": "Bearer " + self._key},
                json=body,
                timeout=self.timeout,
                follow_redirects=False,
            )
        except httpx.HTTPError:
            raise LLMError("Groq connection failed") from None
        if response.status_code in (401, 403):
            raise LLMNotConfigured("Groq did not accept the key")
        if response.status_code == 429:
            raise LLMError("Groq rate limit reached")
        if not response.is_success:
            raise LLMError(f"Groq returned HTTP {response.status_code}")
        usage = Usage()
        try:
            data = response.json()
            stats = data["usage"]
            usage = Usage(input_tokens=stats["prompt_tokens"], output_tokens=stats["completion_tokens"])
            usage.cost_usd = cost(self.model, usage)
            choice = data["choices"][0]
            if choice["finish_reason"] not in ("stop", "tool_calls"):
                raise ValueError
            message = choice["message"]
            text = message.get("content") or ""
            raw = message.get("tool_calls") or []
            if not isinstance(text, str) or (not raw and not text.strip()) or (raw and "tools" not in body):
                raise ValueError
            content: dict[str, Any] = {"role": "assistant", "content": text or None}
            calls = []
            for call in raw:
                fn = call["function"]
                args = json.loads(fn["arguments"])
                if not isinstance(args, dict) or not isinstance(fn["name"], str) or not isinstance(call["id"], str):
                    raise ValueError
                calls.append(ToolCall(call["id"], fn["name"], args))
            if raw:
                content["tool_calls"] = raw
            return Reply(content, text, calls, usage, self.model, time.monotonic() - start)
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            raise LLMError("Groq returned an incomplete response", usage) from None
