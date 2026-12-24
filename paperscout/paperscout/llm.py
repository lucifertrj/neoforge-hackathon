"""One small wrapper around any OpenAI-compatible chat endpoint (local Ollama by default).

Counts tokens and time for every call, so each approach can report its cost.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from functools import lru_cache

from .config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL

# Current settings. The web demo can change them while running (configure()).
SETTINGS = {"base_url": LLM_BASE_URL, "api_key": LLM_API_KEY, "model": LLM_MODEL}


@lru_cache(maxsize=1)
def _client():
    from openai import OpenAI

    return OpenAI(base_url=SETTINGS["base_url"], api_key=SETTINGS["api_key"], timeout=300)


def configure(base_url: str, api_key: str, model: str) -> None:
    SETTINGS.update(base_url=base_url, api_key=api_key or "none", model=model)
    _client.cache_clear()


@dataclass
class Usage:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0
    log: list = field(default_factory=list)

    @property
    def tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


def chat(messages: list[dict], usage: Usage | None = None, tools: list | None = None, temperature: float = 0.0):
    """Returns the assistant message object. Adds token counts and time to `usage`."""
    t = time.time()
    kwargs = {"model": SETTINGS["model"], "messages": messages, "temperature": temperature}
    if tools:
        kwargs["tools"] = tools
    resp = _client().chat.completions.create(**kwargs)
    if usage is not None:
        usage.calls += 1
        usage.seconds += time.time() - t
        if resp.usage:
            usage.prompt_tokens += resp.usage.prompt_tokens
            usage.completion_tokens += resp.usage.completion_tokens
    return resp.choices[0].message
