"""The Claude wrapper against a stand-in server: checks what is sent and how each stop reason is handled."""

import json

import anthropic
import httpx2
import pytest

from rpa.answer import ANSWER_SCHEMA
from rpa.llm import Claude, LLMError, LLMNotConfigured, cost
from rpa.models import Usage


def message(stop="end_turn", content=None, **extra):
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "stop_reason": stop,
        "stop_sequence": None,
        "content": content if content is not None else [{"type": "text", "text": "{}"}],
        "usage": {
            "input_tokens": 1000,
            "output_tokens": 100,
            "cache_read_input_tokens": 5000,
            "cache_creation_input_tokens": 0,
        },
        **extra,
    }


def claude(*replies):
    sent, queue = [], list(replies)

    def handler(request):
        sent.append((request.headers, json.loads(request.content)))
        r = queue.pop(0)
        return r if isinstance(r, httpx2.Response) else httpx2.Response(200, json=r)

    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))
    return Claude("claude-opus-5-6", client=anthropic.Anthropic(api_key="x", http_client=http, max_retries=0)), sent


ASK = dict(system="s", messages=[{"role": "user", "content": "q"}], schema=ANSWER_SCHEMA, effort="medium")


def test_request_shape():
    c, sent = claude(message())
    c.call(**ASK, tools=[{"name": "t", "description": "d", "input_schema": {"type": "object"}}], allow_tools=False)
    headers, body = sent[0]
    assert "server-side-fallback-2026-07-01" in headers["anthropic-beta"] and body["fallbacks"] == "default"
    assert body["output_config"]["effort"] == "medium" and body["tool_choice"] == {"type": "none"}
    # Settings the model rejects outright
    assert not {"temperature", "top_p", "top_k", "thinking"} & body.keys()


def test_tool_calls_and_cost_are_read():
    c, _ = claude(
        message("tool_use", [{"type": "tool_use", "id": "a", "name": "search_index", "input": {"query": "x"}}])
    )
    r = c.call(**ASK)
    assert r.tool_calls[0].input == {"query": "x"}
    assert r.usage.cost_usd == pytest.approx((1000 * 4 + 5000 * 0.2 + 100 * 20) / 1e6)


@pytest.mark.parametrize("stop", ["max_tokens", "schema_enforcement_failed"])
def test_incomplete_reply_is_discarded_retried_and_paid_for(stop):
    half = message(stop, [{"type": "tool_use", "id": "a", "name": "search_index", "input": {}}])
    c, sent = claude(half, message())
    r = c.call(**ASK)
    assert not r.tool_calls and r.usage.output_tokens == 200 and len(sent) == 2
    if stop == "max_tokens":
        assert sent[1][1]["max_tokens"] == 2 * sent[0][1]["max_tokens"]


def test_two_incomplete_replies_fail_with_their_cost():
    c, _ = claude(message("max_tokens"), message("max_tokens"))
    with pytest.raises(LLMError) as e:
        c.call(**ASK)
    assert e.value.usage.output_tokens == 200


def test_refusal_is_reported():
    c, _ = claude(message("refusal", [], stop_details={"type": "refusal", "category": "cyber", "explanation": ""}))
    with pytest.raises(LLMError, match="cyber"):
        c.call(**ASK)


@pytest.mark.parametrize("status, kind", [(401, LLMNotConfigured), (429, LLMError), (529, LLMError)])
def test_api_errors_become_ours(status, kind):
    body = {"type": "error", "error": {"type": "x", "message": "no"}}
    c, _ = claude(httpx2.Response(status, json=body))
    with pytest.raises(kind):
        c.call(**ASK)


def test_missing_credential_is_explained(monkeypatch, tmp_path):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(LLMNotConfigured, match="ANTHROPIC_API_KEY"):
        Claude("claude-opus-5-6").call(**ASK)


def test_unknown_model_is_priced_high():
    u = Usage(input_tokens=1_000_000)
    assert cost("some-new-model", u) >= cost("claude-opus-5-6", u)
