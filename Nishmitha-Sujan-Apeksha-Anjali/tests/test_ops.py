import json
import logging
import os
import time
from datetime import UTC, datetime

from qdrant_client.http.exceptions import ResponseHandlingException

from rpa import ops
from rpa.trace import Trace

from .conftest import ScriptedLLM, say
from .test_api import ASK


def test_budget_blocks_until_midnight_and_then_resets(tmp_path):
    clock = [datetime(2026, 1, 1, 23, 0, tzinfo=UTC)]
    b = ops.DailyBudget(1.0, tmp_path, lambda: clock[0])
    b.add(0.6)
    assert b.wait() == 0
    b.add(0.6)
    assert b.wait() == 3600
    clock[0] = datetime(2026, 1, 2, 0, 0, 1, tzinfo=UTC)
    assert b.wait() == 0


def test_budget_survives_a_restart(tmp_path):
    with Trace("q", "rag", tmp_path) as t, t.step("model", "answer") as s:
        s.usage.cost_usd = 2.0
    assert ops.DailyBudget(1.0, tmp_path).wait() > 0
    assert ops.DailyBudget(0, tmp_path).wait() == 0


def test_server_stops_at_the_budget(client):
    c = client(ScriptedLLM(say(), say(), cost=0.6), daily_budget_usd=0.5)
    assert c.post("/v1/ask", json=ASK).status_code == 200
    r = c.post("/v1/ask/stream", json=ASK)
    assert r.status_code == 429 and "spending limit" in r.json()["detail"] and int(r.headers["Retry-After"]) > 0


def test_prune_deletes_only_old_traces(tmp_path):
    for name in ("20260101-000000-aaaaaaaa.json", "20260102-000000-bbbbbbbb.json", "notes.json"):
        (tmp_path / name).write_text("{}")
    for name in ("20260101-000000-aaaaaaaa.json", "notes.json"):
        os.utime(tmp_path / name, (time.time() - 40 * 86400,) * 2)
    assert ops.prune(tmp_path, 0) == 0
    assert ops.prune(tmp_path, 30) == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == ["20260102-000000-bbbbbbbb.json", "notes.json"]


def test_log_has_the_figures_but_not_the_question_or_the_key(client, caplog):
    caplog.set_level(logging.INFO, "rpa")
    c = client(api_keys="s3cret-key")
    c.post("/v1/ask", json=ASK, headers={"Authorization": "Bearer s3cret-key"})
    line = next(json.loads(r.message) for r in caplog.records if r.name == "rpa")
    assert line["event"] == "answered" and line["status"] == "answered" and line["cost_usd"] > 0 and line["key"]
    assert "MemGPT" not in caplog.text and "s3cret" not in caplog.text


def test_a_qdrant_outage_is_a_503_not_a_crash(client, box, monkeypatch):
    def down(*_, **__):
        raise ResponseHandlingException(ConnectionError("refused"))

    c = client()
    monkeypatch.setattr(box.index.client, "query_points", down)
    assert c.post("/v1/ask", json=ASK).status_code == 503
    assert "search index is not reachable" in c.post("/v1/ask/stream", json=ASK).text
