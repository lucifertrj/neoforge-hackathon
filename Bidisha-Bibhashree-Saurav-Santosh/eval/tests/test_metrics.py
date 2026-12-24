from eval import metrics
from eval.judge import contains, llm_judge


def test_precision_recall_f1():
    assert metrics.precision_recall_f1(3, 1, 3) == (0.75, 0.5, 0.6)
    assert metrics.precision_recall_f1(0, 0, 0) == (None, None, None)


def test_empty_category_is_not_zero():
    assert metrics.accuracy([], "fact_recall") is None


def test_token_estimate():
    assert metrics.estimate_tokens("abcde") == 2


def test_alternatives_and_word_start():
    assert contains("Exam on November 27", "27 nov|november 27")
    assert not contains("I know it", "no")


def test_llm_judge_with_mock():
    assert llm_judge("q", "a", "b", lambda prompt: "Yes.")
    assert not llm_judge("q", "a", "b", lambda prompt: "NO")
