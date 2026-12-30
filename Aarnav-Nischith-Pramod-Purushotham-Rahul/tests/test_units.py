import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from evals.build_graph_gold import build
from evals.common import broken_rules, contains, load_questions, score_facts, score_set
from evals.run import quick_sample
from evals.tune import interval, mcnemar, split_papers
from cite_scout.arxiv_client import ArxivClient, parse_feed
from cite_scout.chunking import split_words
from cite_scout.config import Settings
from cite_scout.graph import GraphQuery, parse_query, run_query
from cite_scout.guardrails import check_answer
from cite_scout.index import BM25, rrf
from cite_scout.library import find_papers, library_records, load_manifest
from cite_scout.llm import LLM, LLMError, parse_json
from cite_scout.models import Evidence, Paper
from cite_scout.systems.guarded import unknown_names

LIBRARY = load_manifest(Settings())
EVIDENCE = [Evidence(1, "x", "T", "S", "It has eight stages and 2,294 tasks at 41.5%."),
            Evidence(2, "y", "T", "S", "Nothing numeric.")]


def test_chunks_overlap_and_lose_nothing():
    text = " ".join(f"Word{i} ends." for i in range(200))
    chunks = split_words(text, 50, 10)
    assert all(len(c.split()) <= 60 for c in chunks)
    assert chunks[0].split()[-10:] == chunks[1].split()[:10]
    assert {w for c in chunks for w in c.split()} == set(text.split())


def test_long_table_is_split():
    assert len(split_words("cell " * 500, 100, 10)) >= 5


def test_bm25_prefers_rare_terms_and_respects_filter():
    index = BM25(["model model text", "model quokka text", "other words"])
    assert index.search("model quokka", 3)[0] == 1
    assert index.search("model quokka", 3, allowed={0}) == [0]
    assert index.search("zebra", 3) == []


def test_rrf_rewards_agreement():
    assert rrf([["a", "b"], ["b", "c"]])[0] == "b"


def test_guardrail_keeps_supported_sentences():
    r = check_answer("It has 8 stages [1]. It covers 2294 tasks at 41.5% [1].", EVIDENCE)
    assert not r.dropped and r.text.count("[1]") == 2


def test_guardrail_drops_wrong_numbers_and_fake_citations():
    r = check_answer("It has 8 stages [1]. It reached 99% [1].\nMade up [7].", EVIDENCE)
    assert "99" not in r.text and "Made up" not in r.text and len(r.dropped) == 2


def test_guardrail_borrows_a_later_citation_but_not_from_a_dropped_sentence():
    assert check_answer("It has stages. There are 8 [1].", EVIDENCE).text.startswith("It has stages.")
    assert check_answer("It has stages. There are 77 [1].", EVIDENCE).text == ""


def test_guardrail_ignores_list_numbers():
    assert check_answer("3. It has eight stages [1].", EVIDENCE).text


def test_names_match_longest_alias_and_case():
    assert [p.paper_id for _, p in find_papers("Does Self-RAG react to CRAG?", LIBRARY)] == \
        ["2310.11511", "2401.15884"]


def test_unknown_names():
    assert unknown_names("What does QLoRA report on HumanEval?", []) == ["QLoRA"]
    assert unknown_names("Compare Self-RAG and DPR", ["Self-RAG", "DPR"]) == []


def test_graph_queries_on_a_known_graph():
    out = {"a": set(), "b": {"a"}, "c": {"a", "b"}, "d": {"c"}, "e": {"a"}}
    assert run_query(GraphQuery("cites_all", ["a", "b"]), out) == ["c"]
    assert run_query(GraphQuery("cites_not", ["a", "b"]), out) == ["e"]
    assert run_query(GraphQuery("cited_by_all", ["b", "c"]), out) == ["a"]
    assert run_query(GraphQuery("cited_by_not", ["c", "b"]), out) == ["b"]
    assert run_query(GraphQuery("two_hop", ["b"]), out) == ["d"]
    assert run_query(GraphQuery("most_cited", []), out) == ["a"]


def test_graph_parser_leaves_other_questions_alone():
    for q in [*load_questions("main"), *load_questions("heldout")]:
        assert parse_query(q["question"], LIBRARY) is None, q["id"]


def test_graph_parser_never_returns_a_wrong_query():
    """It may miss a phrasing, which sends the question to Solution C. It must not misread one."""
    for q in load_questions("graph"):
        got = parse_query(q["question"], LIBRARY)
        assert got is None or (got.op, got.args) == (q["op"], q["args"]), q["id"]


def test_question_files_are_consistent():
    known = {p.paper_id for p in LIBRARY}
    ids = []
    for name in ("main", "heldout"):
        for q in load_questions(name):
            ids.append(q["id"])
            assert (q["kind"] == "missing") == (not q["papers"])
            assert (q["kind"] == "new") == bool(set(q["papers"]) - known), q["id"]
    assert len(ids) == len(set(ids))


def test_scoring():
    assert contains("in 8 areas", "8") and not contains("in 18 areas", "8") and not contains("8.5", "8")
    assert contains("by 9%–19%", "9%-19%")
    q = {"kind": "single", "must": [["12", "twelve"], ["Python"]]}
    assert score_facts(q, "Twelve python repos", False) and not score_facts(q, "Python", False)
    assert score_facts({"kind": "missing", "must": []}, "", True)
    assert score_set({"a"}, {"a", "b"}) == pytest.approx(2 / 3) and score_set(set(), set()) == 1


def test_graph_gold_marks_missing_reference_lists():
    papers = [Paper("1", "First Paper"), Paper("2", "Second Paper"), Paper("3", "Third Paper")]
    records = [None, {"references": [{"title": "First paper", "externalIds": None}]},
               {"references": [{"title": "x", "externalIds": {"ArXiv": "2"}}]}]
    gold = build(papers, records, [{"id": "q1", "op": "cites_all", "args": ["1"]},
                                   {"id": "q2", "op": "cited_by_all", "args": ["1"]}])
    assert gold["q1"] == {"answer": ["2"], "unknown_papers": ["1"]} and gold["q2"]["answer"] is None


def test_arxiv_feed_and_name_lookup(monkeypatch):
    entry = ("<entry><id>http://arxiv.org/abs/{}v2</id><title>{}</title>"
             "<published>{}-01-01T00:00:00Z</published><summary>s</summary></entry>")
    feed = ('<feed xmlns="http://www.w3.org/2005/Atom">'
            + entry.format("2401.00001", "XLoRA: more", 2024) + entry.format("2402.00001", "LoRA: again", 2024)
            + entry.format("2106.09685", "LoRA: Low-Rank\n Adaptation", 2021) + "</feed>")
    papers = parse_feed(feed)
    assert papers[2].title == "LoRA: Low-Rank Adaptation" and papers[2].version == "v2"
    client = ArxivClient(Settings())
    monkeypatch.setattr(client, "search", lambda *a, **k: papers)
    assert client.find_named("LoRA").paper_id == "2106.09685"
    assert client.find_named("Zyphora") is None


@pytest.mark.parametrize("provider", ["ollama", "openai"])
def test_llm_client_over_http(provider):
    seen = {}
    call = {"id": "c1", "function": {"name": "search_index",
                                     "arguments": {"query": "x"} if provider == "ollama" else '{"query": "x"}'}}
    message = {"role": "assistant", "content": "hi", "tool_calls": [call]}
    reply = {"message": message, "prompt_eval_count": 7, "eval_count": 3} if provider == "ollama" else \
        {"choices": [{"message": message}], "usage": {"prompt_tokens": 7, "completion_tokens": 3}}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    llm = LLM(Settings(llm_provider=provider, llm_base_url=f"http://127.0.0.1:{server.server_port}"))
    r = llm.chat([{"role": "user", "content": "q"}], json_mode=True)
    server.shutdown()
    assert (r.text, r.prompt_tokens, r.completion_tokens) == ("hi", 7, 3)
    assert r.tool_calls[0].arguments == {"query": "x"}
    if provider == "ollama":
        assert seen["path"] == "/api/chat" and seen["body"]["options"]["num_ctx"] == 8192
    else:
        assert seen["path"] == "/chat/completions"


def test_llm_error_is_clear(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda *_: None)
    with pytest.raises(LLMError, match="Is the model server running"):
        LLM(Settings(llm_base_url="http://127.0.0.1:9")).chat([{"role": "user", "content": "q"}])


def test_parse_json_is_tolerant():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1} and parse_json("nope") == {}


def test_weighted_fusion():
    assert rrf([["a", "b"], ["b", "a"]], 1, [3, 1])[0] == "a"
    assert rrf([["a", "b"], ["b", "a"]], 1, [1, 3])[0] == "b"


def test_tuning_statistics():
    assert mcnemar(0, 0) == 1 and mcnemar(3, 15) == pytest.approx(0.0075, abs=1e-3)
    assert interval([1.0] * 6, list("aabbcc")) == [1.0, 1.0]
    tune_ids, judge_ids = split_papers(LIBRARY)
    assert not tune_ids & judge_ids and len(tune_ids | judge_ids) == len(LIBRARY)


def test_audit_finds_each_broken_rule():
    r = {"error": None, "refused": False, "route": "plain", "question": "How many?", "invalid_citations": [],
         "cited_papers": ["x"], "answer": "It has 8 [1].",
         "evidence": [{"n": 1, "title": "T", "section": "S", "text": "eight stages"}]}
    assert broken_rules(r) == []
    assert broken_rules(r | {"answer": "It has 77 [1]."}) == ["states a number its sources do not contain"]
    assert len(broken_rules(r | {"answer": "Some.", "cited_papers": [], "invalid_citations": [9]})) == 2


def test_quick_sample_is_balanced():
    kinds = [q["kind"] for q in quick_sample(load_questions("main"))]
    assert sorted(kinds) == sorted(["single", "compare", "new", "missing"] * 2)
    assert len(quick_sample(load_questions("graph"))) == 4


def test_thousands_separators_do_not_matter():
    assert contains("about 1,792 billion tokens", "1792 billion") and contains("2294 tasks", "2,294")


def test_setup_uses_the_bundled_metadata():
    class NoNetwork:
        def by_ids(self, ids):
            raise AssertionError("setup must not call the arXiv API")
    ids = [p.paper_id for p in LIBRARY]
    records = {p.paper_id: p for p in library_records(Settings(), NoNetwork(), ids)}
    assert all(records[i].version and records[i].abstract for i in ids)


def test_client_waits_and_recovers_after_429(monkeypatch, settings):
    pauses, replies = [], [429, 200]

    class Reply:
        def __init__(self, code):
            self.status_code, self.ok, self.headers = code, code == 200, {"Retry-After": "20"}
    client = ArxivClient(settings)
    monkeypatch.setattr("time.sleep", pauses.append)
    monkeypatch.setattr(client._session, "get", lambda *a, **k: Reply(replies.pop(0)))
    assert client._get("https://example.org").ok and 20 in pauses
