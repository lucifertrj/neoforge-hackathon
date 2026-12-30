import pytest

from .conftest import NOTHING, ScriptedLLM, say, search


def test_plain_rag_is_one_search_and_one_call(ask):
    llm = ScriptedLLM(say())
    r = ask(llm, mode="rag")
    assert (r.mode, r.answer.status, r.tool_calls, len(llm.calls)) == ("rag", "answered", 1, 1)


def test_simple_question_stays_on_plain_rag(ask):
    r = ask(ScriptedLLM(say(), route="simple"), mode="auto")
    assert (r.mode, r.tool_calls) == ("rag", 1)


def test_complex_question_goes_straight_to_the_agent(ask):
    r = ask(ScriptedLLM([search("MemGPT accuracy")], say(), route="complex"), mode="auto")
    assert r.mode == "agent"


def test_failed_quick_answer_escalates_and_shares_the_budget(ask):
    llm = ScriptedLLM(NOTHING, [search(f"q{i}") for i in range(6)], say(), route="simple")
    r = ask(llm, mode="auto")
    assert r.mode == "agent" and "agent took over" in r.route
    assert r.tool_calls == 5, "the quick search counts"
    assert 'id="E1"' in llm.main()[1][1][0]["content"], "the agent starts from what was already found"


@pytest.mark.parametrize("question", ["", "   ", "x" * 2001])
def test_bad_questions_are_refused(ask, question):
    with pytest.raises(ValueError):
        ask(ScriptedLLM(), question)
