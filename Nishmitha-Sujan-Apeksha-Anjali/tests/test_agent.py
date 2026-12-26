import itertools

import pytest

from rpa import prompts
from rpa.llm import LLMError
from rpa.trace import load

from .conftest import NOTHING, ScriptedLLM, say, search, weak

FACT = search("MemGPT GPT-4 accuracy deep memory retrieval")


def kinds(settings, result):
    return [s.kind for s in load(result.run_id, settings.runs_dir).steps]


def test_one_search_then_a_verified_answer(ask, settings):
    r = ask(ScriptedLLM([FACT], say()))
    assert r.answer.status == "answered" and r.tool_calls == 1
    c = r.answer.citations[0]
    assert (c.verified, c.paper_id, c.section, c.page) == (True, "2310.08560", "2 Experiments", 6)
    assert kinds(settings, r) == ["model", "tool", "grade", "model", "verify"]


def test_seven_parallel_calls_run_only_five(ask):
    llm = ScriptedLLM([search(f"q{i}") for i in range(7)], NOTHING)
    r = ask(llm)
    assert r.tool_calls == 5
    results = llm.main()[1][1][-1]["content"]
    assert len(results) == 7, "every call needs a result, run or not"
    assert [x["is_error"] for x in results] == [False] * 5 + [True] * 2
    assert llm.main()[1][2] is False, "tools must be off once the budget is gone"


def test_budget_holds_over_many_rounds_including_the_rewrite(ask):
    llm = ScriptedLLM(*[[search(f"q{i}")] for i in range(4)], NOTHING, grades=[weak("better")])
    assert ask(llm).tool_calls == 5


def test_weak_results_are_searched_again_exactly_once(ask, settings):
    llm = ScriptedLLM(
        [search("vague")],
        [search("vaguer")],
        say(evidence="E3"),
        grades=[weak("MemGPT GPT-4 accuracy deep memory retrieval"), weak("never used")],
    )
    r = ask(llm)
    steps = load(r.run_id, settings.runs_dir).steps
    assert [s.input["query"] for s in steps if s.kind == "tool"] == [
        "vague",
        "MemGPT GPT-4 accuracy deep memory retrieval",
        "vaguer",
    ]
    assert sum(s.kind == "grade" for s in steps) == 1, "no point grading once the rewrite is spent"
    assert "looked weak" in llm.main()[1][1][-1]["content"][0]["content"]


def test_strong_results_are_not_searched_again(ask):
    assert ask(ScriptedLLM([FACT], say())).tool_calls == 1


@pytest.mark.parametrize("bad", [{"verdict": "weak", "search": 9, "query": "x"}, {"verdict": "weak"}, LLMError("x")])
def test_a_useless_grade_does_not_stop_the_question(ask, bad):
    r = ask(ScriptedLLM([FACT], say(), grades=[bad]))
    assert r.answer.status == "answered" and r.tool_calls == 1


@pytest.mark.parametrize("limit", [{"deadline_s": 0}, {"max_cost_usd": 0}])
def test_time_and_cost_limits_switch_tools_off(ask, settings, limit):
    for k, v in limit.items():
        setattr(settings, k, v)
    llm = ScriptedLLM([FACT], NOTHING) if "max_cost_usd" in limit else ScriptedLLM(NOTHING)
    r = ask(llm)
    assert r.tool_calls == 0 and llm.main()[-1][2] is False


def test_history_is_append_only(ask):
    llm = ScriptedLLM([FACT], [search("more")], say())
    ask(llm)
    turns = [m for _, m, _ in llm.main()]
    for a, b in itertools.pairwise(turns):
        assert b[: len(a)] == a


def test_section_can_be_read_by_name(ask, settings):
    r = ask(ScriptedLLM([("read_section", {"paper_id": "2310.08560", "section": "evaluation"})], say()))
    assert r.answer.status == "answered" and "grade" not in kinds(settings, r)


def test_new_paper_is_found_then_read(ask):
    r = ask(
        ScriptedLLM(
            [("search_arxiv", {"query": "Memory-R1"})],
            [("read_section", {"paper_id": "2508.19828", "section": "method"})],
            say("PPO and GRPO [1].", "E2", "memory manager is trained with PPO and GRPO"),
        ),
        "Which RL algorithms does Memory-R1 use?",
    )
    assert r.answer.status == "answered" and r.answer.citations[0].paper_id == "2508.19828"


def test_paper_nobody_mentioned_cannot_be_fetched(ask):
    llm = ScriptedLLM([("read_section", {"paper_id": "2508.19828", "section": "method"})], NOTHING)
    ask(llm)
    result = llm.main()[1][1][-1]["content"][0]
    assert result["is_error"] and "search_arxiv first" in result["content"]


def test_paper_named_in_the_question_can_be_fetched(ask):
    r = ask(
        ScriptedLLM(
            [("read_section", {"paper_id": "2508.19828", "section": "method"})],
            say("PPO [1].", "E1", "trained with PPO and GRPO"),
        ),
        "What does arXiv:2508.19828 train with?",
    )
    assert r.answer.status == "answered"


def test_arxiv_outage_does_not_fail_the_question(ask, box):
    box.arxiv.down = True
    llm = ScriptedLLM([("search_arxiv", {"query": "new"}), FACT], say(status="partial"))
    assert ask(llm).answer.status == "partial"
    assert "not available right now" in llm.main()[1][1][-1]["content"][0]["content"]


@pytest.mark.parametrize(
    "call",
    [
        ("delete_everything", {}),
        ("search_index", {}),
        ("search_index", {"query": 5}),
        ("read_section", {"paper_id": "2310.08560", "section": "quantum gravity"}),
    ],
)
def test_bad_tool_calls_come_back_as_errors(ask, call):
    llm = ScriptedLLM([call], NOTHING)
    ask(llm)
    assert llm.main()[1][1][-1]["content"][0]["is_error"]


def test_wrong_quote_gets_one_repair(ask, settings):
    llm = ScriptedLLM([FACT], say(quote="reaches 99.9% accuracy on deep memory retrieval"), say())
    r = ask(llm)
    assert r.answer.status == "answered"
    assert kinds(settings, r)[-3:] == ["verify", "repair", "verify"]
    assert "word for word" in llm.main()[-1][1][-1]["content"]


def test_answer_that_cannot_be_repaired_is_never_called_answered(ask):
    bad = say(quote="reaches 99.9% accuracy on deep memory retrieval")
    assert ask(ScriptedLLM([FACT], bad, bad)).answer.status == "unsupported"


def test_model_failure_leaves_a_trace(ask, settings):
    with pytest.raises(LLMError):
        ask(ScriptedLLM([FACT], LLMError("overloaded")))
    record = load(next(settings.runs_dir.glob("*.json")).stem, settings.runs_dir)
    assert "overloaded" in record.error and record.steps[1].kind == "tool" and record.evidence


def test_a_crashing_tool_costs_one_call_not_the_answer(ask, box, monkeypatch):
    def broken(*_):
        raise RuntimeError("corrupt file")

    monkeypatch.setattr(box.library, "get", broken)
    monkeypatch.setattr(prompts, "agent", lambda *_: "system")
    read = ("read_section", {"paper_id": "2310.08560", "section": "2"})
    llm = ScriptedLLM([read], [search("MemGPT accuracy")], say())
    r = ask(llm)
    assert r.answer.status == "answered" and r.tool_calls == 2
    assert "read_section failed (RuntimeError)" in str(llm.main()[1][1])


def test_a_failed_repair_keeps_the_first_answer(ask):
    r = ask(ScriptedLLM(say(quote="reaches 99.9% accuracy on everything"), LLMError("overloaded")), mode="rag")
    assert r.answer.status == "unsupported" and "92.5%" in r.answer.text
