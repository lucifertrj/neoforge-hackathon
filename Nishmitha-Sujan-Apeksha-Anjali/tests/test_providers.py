import json
from dataclasses import replace

import httpx
import pytest

from rpa import api, sessions
from rpa.config import Settings
from rpa.groq import Groq
from rpa.llm import LLMError, LLMNotConfigured

from .conftest import say
from .test_api import ASK
from .test_gemini import gemini, reply

KEY = "example-provider-secret"


def login(c, provider="local", key=KEY, **headers):
    response = c.post("/v1/session/" + provider, headers={"X-Provider-Key": key, **headers})
    assert response.status_code == 200 and key not in response.text
    return {"X-RPA-Session": response.json()["token"], **headers}


def completion(message):
    return httpx.Response(
        200,
        json={
            "choices": [{"finish_reason": "tool_calls" if message.get("tool_calls") else "stop", "message": message}],
            "usage": {"prompt_tokens": 45, "completion_tokens": 12},
        },
    )


@pytest.mark.parametrize("provider", ["groq", "gemini"])
def test_provider_login_through_answer_and_logout(client, monkeypatch, settings, provider, caplog):
    def check(url, headers, **opts):
        if provider == "groq":
            assert url == "https://api.groq.com/openai/v1/models" and headers == {"Authorization": "Bearer " + KEY}
        else:
            assert url.startswith("https://generativelanguage.googleapis.com/") and headers == {"x-goog-api-key": KEY}
        assert KEY not in url and opts["follow_redirects"] is False
        return httpx.Response(200, json={"data": [{"id": "openai/gpt-oss-120b"}]})

    monkeypatch.setattr(httpx, "get", check)

    def post(url, headers, json, **opts):
        assert headers["Authorization"] == "Bearer " + KEY
        assert json["response_format"] == {"type": "json_object"}
        return completion({"content": say()})

    monkeypatch.setattr(httpx, "post", post)
    if provider == "gemini":
        original = api.connect_model

        def connect(*args, **kwargs):
            instance = original(*args, **kwargs)
            assert instance._key == KEY
            instance._client = gemini(reply({"text": say()}))[0].client
            return instance

        monkeypatch.setattr(api, "connect_model", connect)
    c = client(default_local=True)
    h = login(c, provider)
    assert c.get("/v1/capabilities", headers=h).json()["provider"] == provider
    result = c.post("/v1/ask", headers=h, json=ASK).json()
    assert result["mode"] == "rag" and result["answer"]["citations"][0]["verified"]
    path = "/v1/runs/" + result["run_id"]
    assert c.get(path, headers=h).status_code == 200
    assert c.get(path).status_code == 404
    assert c.get(path, headers=login(c)).status_code == 404
    assert c.delete("/v1/session", headers=h).status_code == 204
    assert c.post("/v1/ask", headers=h, json=ASK).status_code == 410
    for secret in (KEY, h["X-RPA-Session"]):
        assert secret not in caplog.text
        assert secret not in next(settings.runs_dir.glob("*.json")).read_text(encoding="utf-8")


def test_groq_function_call_roundtrip(monkeypatch):
    requests = []

    def post(url, **kwargs):
        requests.append(kwargs["json"])
        if len(requests) == 1:
            return completion(
                {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "abc",
                            "type": "function",
                            "function": {"name": "search_index", "arguments": json.dumps({"query": "memory"})},
                        }
                    ],
                }
            )
        return completion({"content": say()})

    monkeypatch.setattr(httpx, "post", post)
    model = Groq("openai/gpt-oss-120b", KEY, max_tokens=1024, timeout_s=2)
    options = dict(
        system="test",
        schema={},
        effort="low",
        tools=[{"name": "search_index", "description": "find", "input_schema": {}}],
    )
    first = model.call(messages=[], **options)
    assert first.tool_calls[0].input == {"query": "memory"} and first.usage.cost_usd > 0
    messages = [
        {"role": "assistant", "content": first.content},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "abc", "content": "evidence"}]},
    ]
    assert model.call(messages=messages, allow_tools=False, **options).text == say()
    assert requests[1]["messages"][-1] == {"role": "tool", "tool_call_id": "abc", "content": "evidence"}
    assert "tools" not in requests[1]


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_bad_provider_does_not_echo_secrets(client, monkeypatch, status):
    def fail(*args, **kwargs):
        return httpx.Response(status, text=KEY)

    monkeypatch.setattr(httpx, "get", fail)
    monkeypatch.setattr(httpx, "post", fail)
    response = client().post("/v1/session/groq", headers={"X-Provider-Key": KEY})
    assert response.status_code in (403, 429, 503) and KEY not in response.text
    with pytest.raises(LLMNotConfigured if status in (401, 403) else LLMError) as err:
        Groq("model", KEY, max_tokens=32, timeout_s=2).call(system="", schema={}, effort="low", messages=[])
    assert KEY not in str(err.value)


def test_session_expiry_and_limit():
    pool = sessions.Sessions(Settings(max_sessions=1))
    token, session = pool.login("local", "", "test")
    with pytest.raises(api.HTTPException) as e:
        pool.login("local", "", "test")
    assert e.value.status_code == 503
    pool.entries[token] = replace(session, expires=0)
    pool.prune()
    assert not pool.entries
    with pytest.raises(api.HTTPException) as e:
        pool.get(token)
    assert e.value.status_code == 410


def test_server_key_is_separate_and_local_mode_blocks_cloud(client):
    c = client(api_keys="server", local_only=True)
    assert c.post("/v1/session/groq", headers={"X-Provider-Key": KEY}).status_code == 401
    assert c.post("/v1/session/groq", headers={"Authorization": "Bearer server"}).status_code == 400
    headers = login(c, Authorization="Bearer server")
    r = c.post("/v1/ask/stream", headers=headers, json=ASK)
    assert "event: result" in r.text and KEY not in r.text


def test_signin_throttle(client):
    c = client()
    for _ in range(12):
        assert c.post("/v1/session/groq").status_code == 400
    assert c.post("/v1/session/groq").status_code == 429


def test_keys_are_not_saved_in_evaluations(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", KEY)
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    settings = Settings()
    assert settings.groq_key == settings.gemini_key == KEY
    assert KEY not in settings.model_dump_json() and KEY not in repr(settings)


def test_logout_cancels_and_releases_session():
    pool = sessions.Sessions(Settings())
    token, session = pool.login("local", "", "test")
    pool.logout(token)
    assert session.revoked.is_set() and not pool.entries


def test_per_session_capacity_preserves_other_clients(client, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    c = client()
    one, two = login(c), login(c)
    gate = threading.Barrier(3)
    resume = threading.Event()
    original = api.Assistant.ask

    def block(self, question, *args, **kwargs):
        if question == "wait":
            gate.wait(timeout=10)
            resume.wait(10)
        return original(self, question, *args, **kwargs)

    monkeypatch.setattr(api.Assistant, "ask", block)
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(c.post, "/v1/ask", json={"question": "wait"}, headers=one) for _ in range(2)]
        try:
            gate.wait(timeout=10)
            assert c.post("/v1/ask", json=ASK, headers=one).status_code == 429
            assert c.post("/v1/ask", json=ASK, headers=two).status_code == 200
            assert c.delete("/v1/session", headers=one).status_code == 204
        finally:
            resume.set()
        assert all(job.result().status_code == 410 for job in jobs)


@pytest.mark.parametrize("provider,key", [("groq", "AIza-test-secret"), ("gemini", "gsk_test_secret")])
def test_wrong_provider_does_not_forward_key(provider, key, monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: pytest.fail("key was forwarded"))
    with pytest.raises(api.HTTPException) as err:
        sessions.verify(provider, key)
    assert err.value.status_code == 400
