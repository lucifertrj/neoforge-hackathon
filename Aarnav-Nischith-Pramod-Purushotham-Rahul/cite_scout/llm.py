"""Chat client for Ollama's native API and for OpenAI-compatible endpoints.

Ollama is called natively because its OpenAI-compatible route offers no way to set
the context size, and prompts longer than the default are cut without an error.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

import requests

from .config import Settings


class LLMError(RuntimeError):
    pass


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any]
    call_id: str = ""


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0
    raw_message: dict[str, Any] = field(default_factory=dict)


class LLM:
    def __init__(self, settings: Settings) -> None:
        self.s = settings
        if settings.llm_provider not in ("ollama", "openai"):
            raise LLMError(f"LLM_PROVIDER must be 'ollama' or 'openai', not {settings.llm_provider!r}")

    def chat(self, messages: list[dict[str, Any]], tools: list[dict] | None = None,
             json_mode: bool = False) -> LLMResponse:
        start = time.perf_counter()
        base = self.s.llm_base_url.rstrip("/")
        headers = {"Authorization": f"Bearer {self.s.llm_api_key}"} if self.s.llm_api_key else {}
        body: dict[str, Any] = {"model": self.s.llm_model, "messages": messages}
        if tools:
            body["tools"] = tools
        if self.s.llm_provider == "ollama":
            url = f"{base}/api/chat"
            body |= {"stream": False,
                     "options": {"temperature": 0, "seed": 7, "num_ctx": self.s.llm_num_ctx}}
            if json_mode:
                body["format"] = "json"
        else:
            url = f"{base}/chat/completions"
            body["temperature"] = 0
            if json_mode:
                body["response_format"] = {"type": "json_object"}
        data = self._post(url, body, headers)
        reply = self._parse_ollama(data) if self.s.llm_provider == "ollama" else self._parse_openai(data)
        reply.seconds = time.perf_counter() - start
        return reply

    def tool_message(self, call: ToolCall, content: str) -> dict[str, Any]:
        """The message that hands a tool's result back to the model."""
        if self.s.llm_provider == "ollama":
            return {"role": "tool", "tool_name": call.name, "content": content}
        return {"role": "tool", "tool_call_id": call.call_id, "content": content}

    def _post(self, url: str, body: dict, headers: dict, tries: int = 4) -> dict:
        problem = ""
        for attempt in range(tries):
            try:
                r = requests.post(url, json=body, headers=headers, timeout=self.s.llm_timeout)
            except requests.ConnectionError:
                problem = f"cannot reach {url}. Is the model server running?"
            except requests.Timeout:
                raise LLMError(f"no reply within {self.s.llm_timeout:.0f}s") from None
            else:
                if r.ok:
                    return r.json()
                problem = f"HTTP {r.status_code}: {r.text[:300]}"
                if r.status_code != 429 and r.status_code < 500:
                    break  # a bad request will not fix itself
            if attempt < tries - 1:
                time.sleep(2 ** attempt)
        raise LLMError(problem)

    @staticmethod
    def _parse_ollama(data: dict) -> LLMResponse:
        msg = data["message"]
        calls = [ToolCall(c["function"]["name"], _as_dict(c["function"].get("arguments")))
                 for c in msg.get("tool_calls") or []]
        return LLMResponse(msg.get("content") or "", calls, data.get("prompt_eval_count", 0),
                           data.get("eval_count", 0), raw_message=msg)

    @staticmethod
    def _parse_openai(data: dict) -> LLMResponse:
        msg = data["choices"][0]["message"]
        usage = data.get("usage") or {}
        calls = [ToolCall(c["function"]["name"], _as_dict(c["function"].get("arguments")), c.get("id", ""))
                 for c in msg.get("tool_calls") or []]
        return LLMResponse(msg.get("content") or "", calls, usage.get("prompt_tokens", 0),
                           usage.get("completion_tokens", 0), raw_message=msg)


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(value or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def parse_json(text: str) -> dict[str, Any]:
    """Read a JSON object from a reply, tolerating code fences. {} when there is none."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    return _as_dict(match.group(0)) if match else {}
