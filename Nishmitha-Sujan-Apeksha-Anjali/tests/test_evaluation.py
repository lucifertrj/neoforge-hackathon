from pathlib import Path

import pytest
from typer.testing import CliRunner

from rpa.answer import quote_in
from rpa.cli import app
from rpa.config import Settings, get_settings
from rpa.evaluation import questions as q_
from rpa.evaluation import report, scoring
from rpa.evaluation.run import QUESTIONS, Route, Row, Run, run
from rpa.library import load_manifest
from rpa.llm import LLMError
from rpa.models import Answer, PaperMeta, Result, Usage
from rpa.service import Assistant, open_library

from .conftest import NOTHING, ScriptedLLM, say, search

CORPUS = {p.paper_id for p in load_manifest(Path("corpus/papers.yaml"))}


def question(id_, type_="single_fact", papers=("2310.08560",)):
    return q_.Question(
        id=id_, type=type_, question=f"{id_}?", gold="g", evidence=[q_.Evidence(paper=p, quote="q") for p in papers]
    )


def row(id_, arm, type_="single_fact", status="answered", cost=1.0, seconds=10.0):
    result = Result(
        run_id="r",
        question="q",
        mode=arm,
        answer=Answer(status=status, text="t"),
        seconds=seconds,
        usage=Usage(input_tokens=100, cost_usd=cost),
        tool_calls=1,
    )
    return Row(question_id=id_, type=type_, arm=arm, result=result)


def marks(**scores):
    return scoring.Scores(answers={k.replace("_", "/", 1): scoring.Mark(score=v) for k, v in scores.items()})


def test_shipped_questions_are_ten_of_each_and_use_the_right_papers():
    assert q_.structure_problems(q_.load(QUESTIONS), CORPUS) == []


def test_structure_check_catches_mistakes():
    bad = q_.structure_problems(
        [
            question("A"),
            question("A"),
            question("N", "new_paper"),
            question("C", "comparison"),
            question("F", papers=("9999.99999",)),
        ],
        CORPUS,
    )
    text = "\n".join(bad)
    for part in (
        "want 10",
        "used 2 times",
        "N: its paper is in the corpus",
        "comparison needs two",
        "F: its paper is not",
    ):
        assert part in text


def test_gold_quotes_are_in_the_papers():
    library, questions = open_library(Settings(_env_file=None)), q_.load(QUESTIONS)
    if not all(library.parsed(PaperMeta(paper_id=p, title="")) for q in questions for p in q.papers):
        pytest.skip("the papers are not on this machine; `rpa eval check` fetches them")
    assert q_.evidence_problems(questions, library) == []


def test_tuning_queries_do_not_reuse_evaluation_evidence():
    from rpa.evaluation.retrieval import load

    gold = [(e.paper, e.quote) for q in q_.load(QUESTIONS) for e in q.evidence]
    for d in load(Path("evals/retrieval_dev.yaml")):
        assert not any(d.paper == p and (quote_in(d.text, g) or quote_in(g, d.text)) for p, g in gold), d.query


@pytest.fixture
def assistant(settings, box):
    box.library.forget = lambda paper_id: None
    return lambda llm: Assistant(settings, box=box, llm=llm)


def test_run_saves_each_answer_retries_failures_and_does_not_repeat_work(assistant, tmp_path):
    store, qs, seen = Run(tmp_path / "e"), [q for q in q_.load(QUESTIONS) if q.id == "F01"], []
    store.start(Settings(_env_file=None), QUESTIONS)
    run(assistant(ScriptedLLM(LLMError("down"), say())), qs, store, ["rag", "agent"], seen.append)
    assert [(r.arm, bool(r.result)) for r in seen] == [("agent", False), ("rag", True)]
    llm = ScriptedLLM([search("MemGPT accuracy")], NOTHING)
    run(assistant(llm), qs, store, ["rag", "agent"], seen.append)
    assert len(seen) == 3 and all(r.result for r in store.rows())
    assert store.routes()["F01"].route == "complex"


def test_neither_system_always_goes_first_and_one_crash_does_not_end_the_run(assistant, tmp_path):
    store, qs, seen = Run(tmp_path / "e"), q_.load(QUESTIONS), []
    store.start(Settings(_env_file=None), QUESTIONS)
    run(assistant(ScriptedLLM(*[RuntimeError("bug")] * 60)), qs, store, ["rag", "agent"], seen.append)
    assert len(seen) == 60 and all("RuntimeError" in r.error for r in seen)
    assert 8 < [r.arm for r in seen][::2].count("rag") < 22


def test_run_refuses_to_mix_two_setups(tmp_path):
    store = Run(tmp_path / "e")
    store.start(Settings(_env_file=None), QUESTIONS)
    store.start(Settings(_env_file=None), QUESTIONS)
    with pytest.raises(ValueError, match="different settings"):
        store.start(Settings(_env_file=None, top_k=3), QUESTIONS)


def test_run_config_holds_no_secrets(tmp_path):
    store = Run(tmp_path / "e")
    store.start(Settings(_env_file=None, api_keys="s3cret", qdrant_api_key="s3cret"), QUESTIONS)
    assert "s3cret" not in (store.folder / "config.json").read_text()


def test_scoring_order_is_stable_and_mixes_the_systems():
    qs = [question(f"F{i:02}") for i in range(20)]
    rows = [row(q.id, a) for q in qs for a in ("rag", "agent")]
    todo = scoring.queue(qs, rows, scoring.Scores(), {"rag", "agent"}, "s")
    first = [r.arm for _, r in todo][::2]
    assert 3 < first.count("rag") < 17
    after = scoring.queue(
        qs, rows, scoring.Scores(answers={todo[0][1].key: scoring.Mark(score=1)}), {"rag", "agent"}, "s"
    )
    assert [r.key for _, r in after] == [r.key for _, r in todo[1:]]


def test_head_to_head_and_interval():
    qs = [question("A"), question("B"), question("D")]
    rows = [row(q.id, a) for q in qs for a in ("rag", "agent")]
    done = report.outcomes(qs, rows, marks(A_rag=0, A_agent=2, B_rag=2, B_agent=1, D_rag=1, D_agent=1))
    assert report.head_to_head(done, "single_fact") == (1, 1, 1)
    low, high = report.interval(7, 10)
    assert (round(low, 2), round(high, 2)) == (0.40, 0.89)


def test_policies_charge_for_every_answer_they_used():
    qs = [question("A"), question("B"), question("D")]
    rows = [
        row("A", "rag"),
        row("A", "agent", cost=5),
        row("B", "rag", status="not_found"),
        row("B", "agent", cost=5),
        row("D", "rag"),
        row("D", "agent", cost=5),
    ]
    done = report.outcomes(qs, rows, marks(A_rag=2, A_agent=2, B_rag=0, B_agent=2, D_rag=1, D_agent=2))
    fee = Usage(cost_usd=0.1)
    routes = {
        i: Route(question_id=i, route=r, usage=fee, seconds=1)
        for i, r in {"A": "simple", "B": "simple", "D": "complex"}.items()
    }
    got = {p.name: (p.score, round(p.cost, 2), p.to_agent) for p in report.policies(done, routes)}
    assert got == {
        "Always plain RAG": (3, 3.0, 0),
        "Always the agent": (6, 15.0, 3),
        "Classify, then escalate": (6, 12.3, 2),
        "Plain RAG, then escalate": (5, 8.0, 1),
    }
    assert report.best_policy(report.policies(done, routes)).name == "Plain RAG, then escalate"


def test_failed_question_scores_zero():
    done = report.outcomes([question("A")], [Row(question_id="A", type="single_fact", arm="agent", error="x")], marks())
    assert (done[0].score, done[0].status) == (0, "error")


@pytest.mark.parametrize("type_, papers, use, problem", [
    ("single_fact", ("a",), {"calls": ["search_index"], "reached": {"a"}}, ""),
    ("single_fact", ("a",), {"calls": ["search_index"] * 3, "reached": {"a"}}, "3 calls"),
    ("comparison", ("a", "b"), {"calls": ["search_index"], "reached": {"a"}}, "never saw b"),
    ("comparison", ("a",), {"calls": ["search_arxiv"], "reached": {"a"}, "searched_arxiv": True}, "searched arXiv"),
    ("new_paper", ("a",), {"calls": ["search_arxiv"], "reached": {"a"}, "searched_arxiv": True}, ""),
])  # fmt: skip
def test_tool_use_points_to_traces_worth_reading(type_, papers, use, problem):
    assert problem in report.ToolUse(**use).problem(question("Q", type_, papers))
    assert problem or not report.ToolUse(**use).problem(question("Q", type_, papers))


def test_score_traces_and_report_from_the_command_line(assistant, tmp_path, monkeypatch):
    folder = tmp_path / "e"
    store, qs = Run(folder), [q for q in q_.load(QUESTIONS) if q.id == "F01"]
    settings = Settings(_env_file=None)
    store.start(settings, QUESTIONS)
    a = assistant(ScriptedLLM([search("MemGPT accuracy")], say(), say()))
    a.settings.runs_dir = folder / "traces"
    run(a, qs, store, ["rag", "agent"], lambda r: None)

    def cli(*args, keys=""):
        r = CliRunner().invoke(app, ["eval", *map(str, args)], input=keys)
        assert r.exit_code == 0, r.output
        return r.output

    out = cli("score", folder, keys="7\n2\ngood\nq\n")
    assert "Type 0, 1, 2, or q" in out and "1 left" in out
    assert "agent" not in out.lower().replace("gold", ""), "scoring must not say which system answered"
    assert "Not finished" in (cli("report", folder) and (folder / "report.md").read_text())
    cli("score", folder, keys="1\n\n")
    assert "sensible" in cli("traces", folder, keys="y\n\n").lower()
    cli("report", folder)
    text = (folder / "report.md").read_text()
    assert "| F01 | search_index |" in text and "good" in text and "Routing easy questions" in text


def test_run_asks_before_spending(monkeypatch):
    get_settings.cache_clear()
    r = CliRunner().invoke(app, ["eval", "run", "never-created"], input="n\n")
    assert r.exit_code == 1 and "paid calls" in r.output and not Path("never-created").exists()
