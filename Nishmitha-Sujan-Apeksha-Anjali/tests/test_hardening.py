import os
import threading
from pathlib import Path

import pytest
from pydantic import ValidationError

from rpa import ops
from rpa.config import Settings
from rpa.llm import LLMError

from .conftest import ScriptedLLM


@pytest.mark.parametrize("suffix", ["", "/stream"])
def test_provider_details_stay_private(client, settings, suffix):
    c = client(ScriptedLLM(LLMError("private-provider-payload")))
    response = c.post("/v1/ask" + suffix, json={"question": "Explain memory", "mode": "rag"})
    assert response.status_code == (200 if suffix else 502)
    run_id = next(settings.runs_dir.glob("*.json")).stem
    trace = c.get("/v1/runs/" + run_id)
    assert trace.status_code == 200
    assert "private-provider-payload" not in trace.text
    assert "private-provider-payload" not in response.text
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("field", ["max_pdf_pages", "max_pdf_mb", "llm_timeout_s", "max_output_tokens"])
def test_invalid_resource_limits(field):
    with pytest.raises(ValidationError):
        Settings(**{field: 0})


def test_infinite_budget_rejected():
    with pytest.raises(ValidationError):
        Settings(daily_budget_usd=float("inf"))


def test_private_responses_never_cached(client):
    c = client(api_keys="k1")
    for headers, status in [({}, 401), ({"Authorization": "Bearer k1"}, 200)]:
        response = c.get("/v1/papers", headers=headers)
        assert response.status_code == status
        assert response.headers["cache-control"] == "no-store"


def test_unicode_question_round_trip(client):
    c = client()
    question = "MemGPT " + chr(0x1F4DA)
    response = c.post("/v1/ask", json={"question": question, "mode": "rag"})
    assert response.status_code == 200
    assert c.get("/v1/runs/" + response.json()["run_id"]).json()["question"] == question


def test_worker_start_failure_releases_slot(client, monkeypatch):
    c = client(max_concurrent_questions=1)

    def fail_worker(thread):
        if getattr(thread._target, "__name__", "") == "work":
            raise RuntimeError("no workers")
        original(thread)

    original = threading.Thread.start
    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", fail_worker)
        response = c.post("/v1/ask/stream", json={"question": "Explain memory"})
        assert response.status_code == 503
    assert not c.app.state.running
    assert c.post("/v1/ask", json={"question": "Explain memory", "mode": "rag"}).status_code == 200


def test_retention_continues_after_locked_file(tmp_path, monkeypatch):
    locked = tmp_path / "20260101-000000-aaaaaaaa.json"
    other = tmp_path / "20260101-000000-bbbbbbbb.json"
    for path in [locked, other]:
        path.touch()
        os.utime(path, (1000000000, 1000000000))
    unlink = Path.unlink

    def remove(path):
        if path == locked:
            raise PermissionError
        unlink(path)

    monkeypatch.setattr(Path, "unlink", remove)
    assert ops.prune(tmp_path, 1) == 1
    assert locked.exists() and not other.exists()


def test_question_identity_across_checkouts(tmp_path):
    import hashlib

    from rpa.evaluation.questions import fingerprint, matches_fingerprint

    path = tmp_path / "questions.yaml"
    path.write_bytes(b"questions: []\r\n")
    legacy = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    current = fingerprint(path)
    path.write_bytes(b"questions: []\n")
    assert fingerprint(path) == current
    assert matches_fingerprint(path, legacy)
    path.write_bytes(b"questions: [changed]\n")
    assert not matches_fingerprint(path, legacy)
    assert not matches_fingerprint(path, current)
