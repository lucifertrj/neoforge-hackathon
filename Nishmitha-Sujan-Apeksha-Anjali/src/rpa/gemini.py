"""Google's Gemini behind the same interface as Claude, so either can answer.

Free keys allow a few requests a minute, so a full quota is waited out here, as are overload and dropped
connections. That time is recorded apart from what the question really took: a comparison in seconds must not measure
someone's quota or Google's bad day.
"""

import json
import re
import time
from collections.abc import Callable
from typing import Any

from google import genai
from google.genai import errors, types

from .llm import LLMError, LLMNotConfigured, Reply, ToolCall, cost
from .models import Usage

_LEVEL = {"low": "LOW", "medium": "MEDIUM", "high": "HIGH", "xhigh": "HIGH", "max": "HIGH"}
# Replies that are worth asking for once more. Anything else that is not STOP was blocked on purpose.
_BROKEN = {
    "MAX_TOKENS", "MALFORMED_FUNCTION_CALL", "UNEXPECTED_TOOL_CALL", "TOO_MANY_TOOL_CALLS", "MALFORMED_RESPONSE",
    "OTHER",
}  # fmt: skip
_BUSY = (429, 500, 502, 503, 504)
MAX_WAIT = 400.0  # seconds one call may lose to full quotas, overload and dropped connections


class Gemini:
    def __init__(
        self,
        model: str,
        *,
        max_tokens: int = 16_000,
        timeout_s: float = 300,
        client: genai.Client | None = None,
        key: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.model, self.max_tokens = model, max_tokens
        self._key = key
        self._client, self._timeout, self._sleep = client, timeout_s, sleep

    @property
    def client(self) -> genai.Client:
        if self._client is None:
            try:
                self._client = genai.Client(
                    api_key=self._key, http_options=types.HttpOptions(timeout=int(self._timeout * 1000))
                )
            except ValueError as e:
                raise LLMNotConfigured("no Gemini key found; set GEMINI_API_KEY") from e
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()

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
        started, spent, max_tokens = time.monotonic(), Usage(), self.max_tokens
        contents, reason = _contents(messages), ""
        notes: list[str] = []
        for _ in range(2):
            config = types.GenerateContentConfig(
                system_instruction=system,
                max_output_tokens=max_tokens,
                response_mime_type="application/json",
                response_json_schema=schema,
                thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel(_LEVEL[effort])),
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            )
            if tools:
                declared = [
                    types.FunctionDeclaration(
                        name=t["name"], description=t["description"], parameters_json_schema=t["input_schema"]
                    )
                    for t in tools
                ]
                mode = types.FunctionCallingConfigMode.AUTO if allow_tools else types.FunctionCallingConfigMode.NONE
                config.tools = [types.Tool(function_declarations=declared)]
                config.tool_config = types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode=mode))
            response, waited = self._send(contents, config, spent)
            spent = spent + _usage(self.model, response) + Usage(waited_s=waited)
            if response.prompt_feedback and response.prompt_feedback.block_reason:
                raise LLMError(f"the model declined the question ({response.prompt_feedback.block_reason.name})", spent)
            candidate = response.candidates[0] if response.candidates else None
            reason = candidate.finish_reason.name if candidate and candidate.finish_reason else "OTHER"
            parts = (candidate.content.parts or []) if candidate and candidate.content else []
            if reason == "STOP" and parts:
                assert candidate is not None
                calls = [
                    ToolCall(_call_id(p.function_call, i), p.function_call.name or "", dict(p.function_call.args or {}))
                    for i, p in enumerate(parts)
                    if p.function_call
                ]
                return Reply(
                    content=candidate.content,  # sent back untouched: it carries the signatures of the reasoning
                    text=_plain_json("".join(p.text for p in parts if p.text and not p.thought)),
                    tool_calls=calls if allow_tools else [],
                    usage=spent,
                    model=response.model_version or self.model,
                    seconds=time.monotonic() - started - spent.waited_s,
                    notes=notes,
                )
            if reason not in _BROKEN and reason != "STOP":
                raise LLMError(f"the model declined to answer ({reason})", spent)
            notes.append(f"discarded a reply that stopped with {reason}")
            if reason == "MAX_TOKENS":
                max_tokens *= 2
        raise LLMError(f"the model gave no complete reply ({reason})", spent)

    def _send(
        self, contents: list[types.Content], config: types.GenerateContentConfig, spent: Usage
    ) -> tuple[types.GenerateContentResponse, float]:
        waited, unreachable = 0.0, 0
        for attempt in range(10):
            tried = time.monotonic()
            try:
                reply = self.client.models.generate_content(model=self.model, contents=contents, config=config)
                return reply, waited
            except Exception as e:
                # What a failed attempt took is Google's time, not the question's.
                waited += time.monotonic() - tried
                failed = spent + Usage(waited_s=waited)
                if isinstance(e, errors.APIError):
                    if e.code in (401, 403) or "API key" in str(e.message):
                        raise LLMNotConfigured("the Gemini API rejected the key", failed) from e
                    if "PerDay" in json.dumps(e.details, default=str):
                        raise LLMQuotaUsed(f"today's Gemini quota for {self.model} is used up", failed) from e
                    if e.code not in _BUSY:
                        raise LLMError(f"the Gemini API answered {e.code}", failed) from e
                    problem, pause = f"answered {e.code}", _retry_delay(e) or min(60.0, 4.0 * 2**attempt)
                elif isinstance(e, OSError) or type(e).__module__.startswith(("httpx", "httpcore")):
                    unreachable += 1
                    problem, pause = f"could not be reached ({type(e).__name__})", 2.0 * unreachable
                else:
                    raise
                if unreachable > 3 or waited + pause > (min(15, MAX_WAIT) if self._key else MAX_WAIT):
                    raise LLMError(f"the Gemini API {problem}", failed) from e
                self._sleep(pause)
                waited += pause
        raise LLMError("the Gemini API stayed busy; try again later", spent + Usage(waited_s=waited))


class LLMQuotaUsed(LLMNotConfigured):
    """Nothing more can be asked today. Stops an evaluation instead of failing every remaining question."""


def _call_id(call: types.FunctionCall, i: int) -> str:
    return call.id or f"{call.name}-{i}"


def _contents(messages: list[dict[str, Any]]) -> list[types.Content]:
    """The conversation in Gemini's form. Assistant turns are already Gemini's own objects."""
    out: list[types.Content] = []
    names: dict[str, tuple[str, str | None]] = {}
    for m in messages:
        content = m["content"]
        if isinstance(content, types.Content):
            names = {
                _call_id(p.function_call, i): (p.function_call.name or "", p.function_call.id)
                for i, p in enumerate(content.parts or [])
                if p.function_call
            }
            out.append(content)
        elif isinstance(content, str):
            out.append(types.Content(role="user", parts=[types.Part(text=content)]))
        else:
            parts = []
            for block in content:
                name, own_id = names[block["tool_use_id"]]
                key = "error" if block.get("is_error") else "output"
                response = types.FunctionResponse(name=name, id=own_id, response={key: block["content"]})
                parts.append(types.Part(function_response=response))
            out.append(types.Content(role="user", parts=parts))
    return out


def _plain_json(text: str) -> str:
    """With tools switched on, the model sometimes wraps its JSON in a code fence."""
    fenced = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, re.S)
    return fenced[1] if fenced else text


def _retry_delay(e: errors.APIError) -> float:
    found = re.search(r'"retryDelay":\s*"([\d.]+)s"', json.dumps(e.details, default=str))
    return float(found[1]) + 1 if found else 0.0


def _usage(model: str, response: types.GenerateContentResponse) -> Usage:
    u = response.usage_metadata
    if u is None:
        return Usage()
    cached = u.cached_content_token_count or 0
    usage = Usage(
        input_tokens=(u.prompt_token_count or 0) - cached,
        output_tokens=(u.candidates_token_count or 0) + (u.thoughts_token_count or 0),
        cache_read_tokens=cached,
    )
    usage.cost_usd = cost(model, usage)
    return usage
