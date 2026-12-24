from eval.adapters import FullHistoryAdapter
from eval.dataset_source import build_questions, build_sessions
from eval.judge import score
from eval.runner import Reply, evaluate

UNKNOWN = next(q for q in build_questions() if q["category"] == "abstention")


def test_honest_answer_passes_and_invention_fails():
    assert score(UNKNOWN, "I don't have that information.")["correct"]
    assert not score(UNKNOWN, "Your CGPA is 8.4.")["correct"]


def test_runner_scores_abstention_with_mock_model():
    model = lambda prompt: Reply("I don't have that information.", 10, 5, False)
    result = evaluate(FullHistoryAdapter(), build_sessions(), [UNKNOWN], model)
    assert result["status"] == "OK"
    assert result["metrics"]["abstention_accuracy"] == 1.0


def test_without_model_nothing_is_scored():
    result = evaluate(FullHistoryAdapter(), build_sessions(), [UNKNOWN], None, "no key")
    assert result["status"] == "NOT RUN" and result["metrics"] is None
    assert result["estimated_context_tokens"] > 0
