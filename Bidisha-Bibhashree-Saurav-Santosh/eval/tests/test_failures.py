from eval.adapters import FullHistoryAdapter
from eval.dataset_source import build_questions, build_sessions
from eval.runner import Reply, evaluate


def run(model, monkeypatch):
    monkeypatch.setenv("EVAL_RETRY_SECONDS", "0")
    return evaluate(FullHistoryAdapter(), build_sessions(), build_questions()[:2], model)


def test_api_errors_are_not_scored(monkeypatch):
    def broken(prompt):
        raise RuntimeError("429")

    out = run(broken, monkeypatch)
    assert out["status"] == "NOT RUN" and out["metrics"] is None and len(out["errors"]) == 2


def test_empty_reply_is_not_scored(monkeypatch):
    out = run(lambda prompt: Reply("", 1, 0, False), monkeypatch)
    assert out["records"] == [] and len(out["errors"]) == 2
