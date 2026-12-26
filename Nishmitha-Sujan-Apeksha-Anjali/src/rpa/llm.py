"""One wrapper around the Claude API: every stop reason handled, every token counted."""

import os
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import anthropic

from .models import Usage

# USD per million tokens: input, output, cache read. Cache writes cost 1.25x input.
# Check against https://claude.com/pricing before relying on the dollar figures.
PRICES: dict[str, tuple[float, float, float]] = {
    "openai/gpt-oss-120b": (0.33, 0.71, 0.33),
    "llama-3.3-70b-versatile": (0.59, 0.79, 0.59),
    "claude-fable-5-2": (8, 40, 0.20),
    "claude-opus-5-6": (4, 20, 0.20),
    "claude-opus-5-5": (4, 20, 0.20),
    "claude-opus-4-8": (5, 25, 0.50),
    "claude-sonnet-5-6": (2, 10, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    # https://aistudio.google.com/docs/pricing, paid tier, December 2026. Free keys are not charged; the figures then
    # show what the same tokens would cost.
    "gemini-4-carbon": (4, 20, 0.20),
    "gemini-4-neon": (3, 15, 0.15),
    "gemini-helium": (1.50, 7.50, 0.075),
    "gemini-4-hydrogen": (1.50, 7.50, 0.075),
    "gemini-3.5-flash-lite": (0.30, 2.50, 0.03),
    "gemini-3.1-flash-lite": (0.25, 1.50, 0.025),
}
_DEAREST = max(PRICES.values(), key=lambda p: p[1])


class LLMError(RuntimeError):
    """The model gave nothing usable. `usage` is what the failed attempts cost."""

    def __init__(self, message: str, usage: Usage | None = None):
        super().__init__(message)
        self.usage = usage or Usage()


class LLMNotConfigured(LLMError):
    """No credential, or one that was rejected."""


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class Reply:
    content: Any  # exactly what must be sent back as the assistant turn
    text: str
    tool_calls: list[ToolCall]
    usage: Usage
    model: str = ""
    seconds: float = 0.0
    notes: list[str] = field(default_factory=list)


class LLM(Protocol):
    def call(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        schema: dict[str, Any],
        effort: str,
        tools: list[dict[str, Any]] | None = None,
        allow_tools: bool = True,
    ) -> Reply: ...


class Claude:
    def __init__(
        self, model: str, *, max_tokens: int = 16_000, timeout_s: float = 300, client: anthropic.Anthropic | None = None
    ):
        self.model, self.max_tokens = model, max_tokens
        self._client = client
        self._timeout = timeout_s

    @property
    def client(self) -> anthropic.Anthropic:
        if self._client is None:
            self._client = anthropic.Anthropic(max_retries=2)
        return self._client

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
        """One turn. The final text always follows `schema`; a turn may instead be tool calls.

        Cut-off and schema-breaking replies are discarded and asked for once more.
        """
        request: dict[str, Any] = {
            "model": self.model,
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": messages,
            "cache_control": {"type": "ephemeral"},
            "output_config": {"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            # A request declined by the safety filters is re-run on another model instead of failing.
            "betas": ["server-side-fallback-2026-07-01"],
            "fallbacks": "default",
        }
        if tools:
            request["tools"] = tools
            request["tool_choice"] = {"type": "auto" if allow_tools else "none"}

        started, spent, max_tokens = time.monotonic(), Usage(), self.max_tokens
        notes: list[str] = []
        for _ in range(2):
            response = self._send({**request, "max_tokens": max_tokens}, spent)
            spent = spent + _usage(response)
            stop = response.stop_reason
            if stop in ("end_turn", "tool_use", "stop_sequence"):
                calls = [ToolCall(b.id, b.name, dict(b.input)) for b in response.content if b.type == "tool_use"]
                texts = [b.text for b in response.content if b.type == "text"]
                return Reply(
                    content=response.content,
                    text=texts[-1] if texts else "",
                    tool_calls=calls if stop == "tool_use" else [],
                    usage=spent,
                    model=response.model,
                    seconds=time.monotonic() - started,
                    notes=notes,
                )
            if stop == "refusal":
                category = getattr(response.stop_details, "category", None) or "unspecified"
                raise LLMError(f"the model declined to answer (category: {category})", spent)
            notes.append(f"discarded a reply that stopped with {stop}")
            if stop == "max_tokens":
                max_tokens *= 2
        raise LLMError(f"the model gave no complete reply ({stop})", spent)

    def _send(self, request: dict[str, Any], spent: Usage) -> Any:
        try:
            # An explicit timeout also tells the SDK that a long non-streaming reply is expected.
            return self.client.beta.messages.create(**request, timeout=self._timeout)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
            raise LLMNotConfigured("the Claude API rejected the credential", spent) from e
        except anthropic.RateLimitError as e:
            raise LLMError("the Claude API is rate limiting this key; try again shortly", spent) from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"the Claude API answered {e.status_code}", spent) from e
        except anthropic.APIConnectionError as e:
            raise LLMError("the Claude API could not be reached", spent) from e
        except (anthropic.AnthropicError, TypeError) as e:
            if "auth" in str(e).lower() or "credential" in str(e).lower() or "api_key" in str(e).lower():
                raise LLMNotConfigured("no Claude credential found; set ANTHROPIC_API_KEY", spent) from e
            raise


def connect_model(model: str, *, max_tokens: int, timeout_s: float, key: str | None = None) -> LLM:
    if model.startswith("groq/"):
        from .groq import Groq

        return Groq(
            model.removeprefix("groq/"),
            key if key is not None else os.getenv("GROQ_API_KEY", ""),
            max_tokens=max_tokens,
            timeout_s=timeout_s,
        )
    if model.startswith("gemini"):
        from .gemini import Gemini

        return Gemini(model, max_tokens=max_tokens, timeout_s=timeout_s, key=key)
    return Claude(model, max_tokens=max_tokens, timeout_s=timeout_s)


def cost(model: str, usage: Usage) -> float:
    """Unknown models are priced as the dearest known one, so the cost ceiling errs on the safe side."""
    dollars_in, dollars_out, dollars_read = PRICES.get(model, _DEAREST)
    return (
        usage.input_tokens * dollars_in
        + usage.cache_write_tokens * dollars_in * 1.25
        + usage.cache_read_tokens * dollars_read
        + usage.output_tokens * dollars_out
    ) / 1e6


def _usage(response: Any) -> Usage:
    u = response.usage
    usage = Usage(
        input_tokens=u.input_tokens or 0,
        output_tokens=u.output_tokens or 0,
        cache_read_tokens=u.cache_read_input_tokens or 0,
        cache_write_tokens=u.cache_creation_input_tokens or 0,
    )
    usage.cost_usd = cost(response.model, usage)
    return usage
