import json
from dataclasses import replace

import pytest
from conftest import ALPHA, BETA, GAMMA, NEW, FakeArxiv
from evals import run
from evals.report import score
from evals.run import run_one
from evals.tune import tune
from cite_scout.arxiv_client import ArxivError
from cite_scout.library import ingest, load_parsed
from cite_scout.llm import ToolCall
from cite_scout.systems import SYSTEMS


def test_ingest_parses_sections_and_references(ctx, settings):
    doc = load_parsed(settings, GAMMA.paper_id)
    assert [s.title for s in doc.sections][-3:] == ["Abstract", "1 Introduction", "2 Results"]
    assert "AlphaNet" in doc.references and "87.5%" in doc.sections[-1].text
    assert ctx.graph.cites[GAMMA.paper_id].keys() == {ALPHA.paper_id, BETA.paper_id}


def test_ingest_skips_finished_files_and_reports_wrong_ids(ctx, settings):
    ctx.retriever.base.client.close()
    arxiv, lines = FakeArxiv(settings), []
    settings.manifest.write_text(json.dumps([
        {"paper_id": ALPHA.paper_id, "title": ALPHA.title}, {"paper_id": BETA.paper_id, "title": "Protein folding"}]))
    with pytest.raises(RuntimeError, match="1 of 2 papers are ready"):
        ingest(settings, arxiv, log=lines.append)
    ingest(settings, arxiv, log=lines.append, allow_missing=True)
    assert arxiv.downloads == 0
    assert any(line.startswith(f"FAILED {BETA.paper_id}: expected") for line in lines)


def test_baseline(ctx):
    ctx.llm.script = ["It reaches 87.5% [1]."]
    a = SYSTEMS["baseline"]("What accuracy does AlphaNet reach?", ctx)
    assert a.cited and not a.refused and ctx.trace.prompt_tokens == 10


def test_corrective_rewrites_then_uses_arxiv(ctx):
    ctx.llm.script = ['{"relevant": []}', '{"query": "DeltaBench cooking"}', '{"relevant": []}',
                      "It has 640 tasks [1].", '{"supported": true}']
    a = SYSTEMS["a"]("How many tasks does DeltaBench have?", ctx)
    assert a.route == "arxiv" and NEW.paper_id in {e.paper_id for e in a.evidence}


def test_corrective_refuses_after_two_failed_checks(ctx):
    bad = '{"supported": false, "problem": "wrong"}'
    ctx.llm.script = ['{"relevant": [1, 2]}', "Guess [1].", bad, "Guess [1].", bad]
    assert SYSTEMS["a"]("What accuracy does AlphaNet reach?", ctx).refused


def test_agent_stops_at_five_tools(ctx):
    call = [ToolCall("search_index", {"query": "accuracy"})]
    ctx.llm.script = [call] * 5 + ["87.5% [1]."]
    a = SYSTEMS["b"]("What accuracy does AlphaNet reach?", ctx)
    assert a.route.count("search_index") == 5 and ctx.llm.calls[-1]["tools"] is None
    assert len({(e.paper_id, e.section, e.text) for e in a.evidence}) == len(a.evidence)


def test_agent_survives_bad_calls(ctx):
    ctx.llm.script = [[ToolCall("nope", {}), ToolCall("search_index", {"wrong": 1}),
                       ToolCall("read_section", {"paper_id": ALPHA.paper_id, "section": "Results"})], "87.5% [1]."]
    a = SYSTEMS["b"]("What accuracy does AlphaNet reach?", ctx)
    assert a.cited[0].section == "2 Results"
    replies = [m["content"] for m in ctx.llm.calls[-1]["messages"] if m["role"] == "tool"]
    assert replies[0].startswith("Error") and replies[1].startswith("Error")


def test_guarded_scopes_and_compares_without_a_router_call(ctx):
    ctx.llm.script = ["It reaches 87.5% [1]."]
    a = SYSTEMS["c"]("What accuracy does AlphaNet reach?", ctx)
    assert a.route == "scoped" and {e.paper_id for e in a.evidence} == {ALPHA.paper_id}
    ctx.start()
    ctx.llm.script = ["Both reach 87.5% [1, 4]."]
    a = SYSTEMS["c"]("Compare the accuracy of AlphaNet and BetaRAG", ctx)
    assert a.route == "compare" and {e.paper_id for e in a.evidence} == {ALPHA.paper_id, BETA.paper_id}


def test_guarded_fetches_a_new_paper_for_one_question_only(ctx):
    ctx.llm.script = ['{"papers": [{"name": "DeltaBench", "search": "agents"}]}', "It has 640 tasks [1]."]
    a = SYSTEMS["c"]("How many tasks does DeltaBench have?", ctx)
    assert a.route == "fetch" and "640" in a.text and a.cited[0].paper_id == NEW.paper_id
    ctx.start()
    assert NEW.paper_id not in {c.paper_id for c in ctx.retriever.search("DeltaBench cooking tasks", 20)}
    assert ctx.document(NEW.paper_id) is None  # its cached file must not leak either


def test_guarded_refuses_an_unknown_paper(ctx):
    ctx.llm.script = ['{"papers": []}']
    a = SYSTEMS["c"]("What does ZyphoraRAG-9 report?", ctx)
    assert a.refused and "ZyphoraRAG-9" in a.text


def test_guarded_retries_then_refuses_invented_numbers(ctx):
    ctx.llm.script = ["It reaches 99.9% [1].", "It reaches 98% [1]."]
    assert SYSTEMS["c"]("What accuracy does AlphaNet reach?", ctx).refused


def test_graph_lane_uses_no_tokens_and_shows_proof(ctx):
    a = SYSTEMS["d"]("Which papers cite both AlphaNet and BetaRAG?", ctx)
    assert a.route == "graph" and "GammaTree" in a.text and ctx.llm.calls == []
    assert len(a.cited) == 2 and all(e.paper_id == GAMMA.paper_id for e in a.cited)
    assert "AlphaNet" in a.cited[0].text
    ctx.start()
    two_hop = SYSTEMS["d"]("Which library papers cite a paper that cites AlphaNet?", ctx)
    assert "GammaTree" in two_hop.text and "BetaRAG" not in two_hop.text.split("match:")[1]


def test_other_questions_fall_through_to_c(ctx):
    ctx.llm.script = ["It reaches 87.5% [1]."]
    assert SYSTEMS["d"]("What accuracy does AlphaNet reach?", ctx).route == "scoped"


def test_network_failure_is_an_error_not_a_correct_refusal(ctx, monkeypatch):
    def offline(*_):
        raise ArxivError("HTTP 503")
    monkeypatch.setattr(ctx.arxiv, "find_named", offline)
    ctx.llm.script = ['{"papers": []}']
    q = {"id": "x", "kind": "missing", "question": "What does ZyphoraRAG-9 report?", "papers": [], "must": []}
    r = run_one(q, "c", ctx)
    assert "could not be reached" in r["answer"] and r["error"].startswith("arXiv unreachable")
    assert score(q, r, {}) == 0.0


def test_unchecked_c_lets_an_invented_number_through(ctx):
    ctx.llm.script = ["It reaches 99.9% [1]."]
    assert "99.9" in SYSTEMS["c0"]("What accuracy does AlphaNet reach?", ctx).text


def test_tuning_hides_abstracts_and_returns_a_grid_point(ctx):
    papers = [replace(p, abstract=f"{p.title} is one method that we describe with care in this text.")
              for p in ctx.papers]
    result = tune(ctx.retriever.base, papers)
    assert result["trials"] == 45 and result["best"]["pool"] in (10, 30, 50)
    assert set(result["methods"]) == {"dense", "bm25", "hybrid", "default"}
    assert result["methods"]["hybrid"]["tune"] == max(row[-1] for row in result["fusion_grid"])


def test_runner_finishes_one_system_before_the_next(ctx, settings, monkeypatch, tmp_path):
    order = []
    monkeypatch.setattr(run, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(run, "Settings", lambda: settings)
    monkeypatch.setattr(run.Context, "open", lambda s: ctx)
    monkeypatch.setattr(run, "run_one", lambda q, system, c: order.append((system, q["id"])) or {
        "error": None, "refused": False, "seconds": 1.0, "tokens": 1})
    monkeypatch.setattr("sys.argv", ["run", "--sets", "main", "--systems", "c", "d", "--limit", "2"])
    ctx.llm.script = ["ready"]
    run.main()
    assert order == [("c", "m01"), ("c", "m02"), ("d", "m01"), ("d", "m02")]


def test_ingest_stops_at_once_when_arxiv_limits_requests(settings, monkeypatch):
    arxiv, asked = FakeArxiv(settings), []

    def refuse(paper):
        asked.append(paper.paper_id)
        raise ArxivError("arXiv is limiting requests right now")
    monkeypatch.setattr(arxiv, "download", refuse)
    with pytest.raises(RuntimeError, match="0 of 3 papers are ready"):
        ingest(settings, arxiv, log=lambda *_: None)
    assert len(asked) == 1
