"""The Gemini adapter against a stand-in server."""

import json

import httpx2
import pytest
from google import genai
from google.genai import types

from rpa.answer import ANSWER_SCHEMA
from rpa.gemini import Gemini, LLMQuotaUsed
from rpa.llm import LLMError, LLMNotConfigured, connect_model

TOOL = {
    "name": "search_index",
    "description": "d",
    "strict": True,
    "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}},
}
ASK = dict(system="be exact", schema=ANSWER_SCHEMA, effort="medium")
Q = [{"role": "user", "content": "q"}]


def reply(*parts, reason="STOP", **extra):
    usage = {"promptTokenCount": 1000, "cachedContentTokenCount": 400, "candidatesTokenCount": 50}
    return {
        "candidates": [{"content": {"role": "model", "parts": list(parts)}, "finishReason": reason}],
        "usageMetadata": usage | {"thoughtsTokenCount": 30},
        "modelVersion": "gemini-x",
        **extra,
    }


def error(code, message="busy", **details):
    body = {"error": {"code": code, "message": message, "status": "X", "details": [details] if details else []}}
    return httpx2.Response(code, json=body)


def gemini(*replies):
    sent, slept, queue = [], [], list(replies)

    def handler(request):
        sent.append(json.loads(request.content))
        r = queue.pop(0)
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, httpx2.Response) else httpx2.Response(200, json=r)

    http = httpx2.Client(transport=httpx2.MockTransport(handler))
    client = genai.Client(api_key="x", http_options=types.HttpOptions(httpx_client=http))
    return Gemini("gemini-x", client=client, sleep=slept.append), sent, slept


def test_a_tool_turn_goes_back_with_its_signature_and_result():
    call = {"functionCall": {"name": "search_index", "args": {"query": "zep"}}, "thoughtSignature": "c2ln"}
    g, sent, _ = gemini(reply(call), reply({"text": '{"a": 1}'}))
    first = g.call(**ASK, messages=Q, tools=[TOOL])
    assert first.tool_calls[0].name == "search_index" and first.tool_calls[0].input == {"query": "zep"}
    result = {"type": "tool_result", "tool_use_id": first.tool_calls[0].id, "content": "found", "is_error": False}
    history = [*Q, {"role": "assistant", "content": first.content}, {"role": "user", "content": [result]}]
    second = g.call(**ASK, messages=history, tools=[TOOL], allow_tools=False)
    assert second.text == '{"a": 1}' and not second.tool_calls
    body = sent[1]
    assert body["contents"][1]["parts"][0]["thoughtSignature"] == "c2ln"
    answer = body["contents"][2]["parts"][0]["functionResponse"]
    assert answer["name"] == "search_index" and answer["response"] == {"output": "found"}
    assert body["toolConfig"]["functionCallingConfig"]["mode"] == "NONE"
    assert sent[0]["generationConfig"]["thinkingConfig"] == {"thinking_level": "MEDIUM"}


def test_tokens_count_reasoning_and_keep_cached_input_apart():
    g, *_ = gemini(reply({"text": "{}"}))
    u = g.call(**ASK, messages=Q).usage
    assert (u.input_tokens, u.cache_read_tokens, u.output_tokens) == (600, 400, 80)


def test_reasoning_and_code_fences_stay_out_of_the_answer():
    g, *_ = gemini(reply({"text": "hmm", "thought": True}, {"text": '```json\n{"a": 1}\n```'}))
    assert g.call(**ASK, messages=Q).text == '{"a": 1}'


def test_a_full_quota_is_waited_out_and_not_counted_as_work():
    g, _, slept = gemini(error(429, retryDelay="20s"), reply({"text": "{}"}))
    r = g.call(**ASK, messages=Q)
    assert slept == [21.0] and r.usage.waited_s == pytest.approx(21.0, abs=0.5)


def test_a_used_up_day_stops_everything():
    g, _, slept = gemini(error(429, violations=[{"quotaId": "GenerateRequestsPerDayPerProject"}]))
    with pytest.raises(LLMQuotaUsed):
        g.call(**ASK, messages=Q)
    assert not slept and issubclass(LLMQuotaUsed, LLMNotConfigured)


@pytest.mark.parametrize("code, message, kind", [
    (403, "denied", LLMNotConfigured), (400, "API key not valid", LLMNotConfigured), (400, "bad schema", LLMError),
])  # fmt: skip
def test_errors_that_waiting_cannot_fix(code, message, kind):
    g, _, slept = gemini(error(code, message))
    with pytest.raises(LLMError) as e:
        g.call(**ASK, messages=Q)
    assert type(e.value) is kind and not slept


def test_broken_replies_are_retried_and_blocked_ones_are_not():
    g, sent, _ = gemini(reply({"text": "{"}, reason="MAX_TOKENS"), reply({"text": "{}"}))
    assert g.call(**ASK, messages=Q).usage.output_tokens == 160
    assert sent[1]["generationConfig"]["maxOutputTokens"] == 2 * sent[0]["generationConfig"]["maxOutputTokens"]
    g, sent, _ = gemini(reply(reason="RECITATION"))
    with pytest.raises(LLMError, match="RECITATION"):
        g.call(**ASK, messages=Q)
    assert len(sent) == 1


def test_the_model_name_chooses_the_provider():
    assert isinstance(connect_model("gemini-x", max_tokens=1, timeout_s=1), Gemini)
    assert not isinstance(connect_model("claude-opus-5-6", max_tokens=1, timeout_s=1), Gemini)


def test_a_dropped_connection_is_tried_again_but_not_for_ever():
    lost = httpx2.ReadTimeout("slow")
    g, sent, _ = gemini(lost, lost, reply({"text": "{}"}))
    assert g.call(**ASK, messages=Q).text == "{}" and len(sent) == 3
    g, sent, _ = gemini(*[lost] * 9)
    with pytest.raises(LLMError, match="could not be reached \\(ReadTimeout\\)"):
        g.call(**ASK, messages=Q)
    assert len(sent) == 4
