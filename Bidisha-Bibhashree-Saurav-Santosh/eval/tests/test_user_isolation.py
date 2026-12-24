from eval.adapters import FullHistoryAdapter, VectorRetrievalAdapter
from eval.dataset_source import build_questions, build_sessions
from eval.runner import Reply, evaluate


class LeakyBridge:
    """Deliberately ignores user_id, to prove the leak check notices."""

    def __init__(self):
        self.rows = []

    def reset_user(self, user_id):
        pass

    def index_messages(self, user_id, messages):
        self.rows += [m["text"] for m in messages]

    def search_messages(self, user_id, query, limit):
        return self.rows[:limit]


def run(adapter):
    questions = [q for q in build_questions() if q["category"] == "user_isolation"]
    model = lambda prompt: Reply("I don't have that information.", 1, 1, False)
    return evaluate(adapter, build_sessions(), questions, model)


def test_other_user_gets_no_context():
    assert run(FullHistoryAdapter())["context_leaks"] == 0


def test_leak_is_detected():
    assert run(VectorRetrievalAdapter(LeakyBridge()))["context_leaks"] == 4


def test_evaluation_ids_are_namespaced():
    adapter = FullHistoryAdapter()
    adapter.ingest("student_01", build_sessions())
    assert list(adapter._history) == ["eval__student_01"]
