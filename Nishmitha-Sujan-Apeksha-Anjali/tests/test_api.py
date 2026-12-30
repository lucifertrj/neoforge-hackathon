import json

import pytest
from typer.testing import CliRunner

from rpa.cli import app as cli
from rpa.config import get_settings
from rpa.llm import LLMError, LLMNotConfigured

from .conftest import ScriptedLLM, say, search

ASK = {"question": "How accurate is MemGPT?", "mode": "rag"}


def test_ask_then_fetch_its_trace(client):
    c = client()
    r = c.post("/v1/ask", json=ASK).json()
    assert r["answer"]["status"] == "answered"
    assert c.get(f"/v1/runs/{r['run_id']}").json()["steps"][0]["name"] == "search_index"
    assert c.get("/v1/runs/nope").status_code == 404


def test_stream_sends_each_step_then_the_result(client):
    body = (
        client(ScriptedLLM([search("MemGPT accuracy")], say()))
        .post("/v1/ask/stream", json={**ASK, "mode": "agent"})
        .text
    )
    events = [e.split("\n") for e in body.strip().split("\n\n")]
    assert [e[0] for e in events] == ["event: open"] + ["event: start", "event: step"] * 5 + ["event: result"]
    assert json.loads(events[-1][1][6:])["tool_calls"] == 1


def test_stream_reports_failure_and_frees_its_slot(client):
    c = client(ScriptedLLM(LLMError("overloaded"), say()), max_concurrent_questions=1)
    assert "event: error" in c.post("/v1/ask/stream", json=ASK).text
    assert c.post("/v1/ask", json=ASK).status_code == 200


@pytest.mark.parametrize("error, status", [(LLMError("x"), 502), (LLMNotConfigured("x"), 503)])
def test_model_failures_have_a_status(client, error, status):
    assert client(ScriptedLLM(error)).post("/v1/ask", json=ASK).status_code == status


def test_keys_guard_everything_but_health_and_the_page(client):
    c = client(api_keys="k1, k2")
    assert c.post("/v1/ask", json=ASK).status_code == 401
    assert c.get("/v1/papers", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert c.get("/v1/papers", headers={"Authorization": "Bearer k2"}).status_code == 200
    assert c.get("/healthz").status_code == c.get("/").status_code == 200


@pytest.mark.parametrize(
    "body", [{}, {"question": ""}, {"question": "x" * 2001}, {"question": "  "}, {"question": "x", "mode": "turbo"}]
)
def test_bad_requests(client, body):
    assert client().post("/v1/ask", json=body).status_code == 422


def test_ready_means_there_is_an_index(client, box):
    assert client().get("/readyz").json()["passages"] == box.index.count()


def test_public_bind_without_keys_is_refused(monkeypatch):
    monkeypatch.setenv("RPA_API_KEYS", "")
    get_settings.cache_clear()
    r = CliRunner().invoke(cli, ["serve", "--host", "0.0.0.0"])
    get_settings.cache_clear()
    assert r.exit_code == 2 and "RPA_API_KEYS" in r.output
