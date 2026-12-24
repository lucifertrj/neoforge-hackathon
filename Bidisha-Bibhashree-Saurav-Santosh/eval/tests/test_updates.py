from eval.adapters import RecallAdapter
from eval.dataset_source import build_questions, build_sessions
from eval.judge import score

EXAM = next(q for q in build_questions() if q["question"] == "What is the date of my Python exam?")


class FakeBridge:
    def __init__(self):
        self.seen = []

    def reset_user(self, user_id):
        self.seen.clear()

    def ingest_session(self, user_id, session):
        self.seen.append(session["timestamp"])

    def search_facts(self, user_id, query, limit):
        return []


def test_current_date_passes_and_stale_date_fails():
    assert score(EXAM, "It is on 27 November 2026.")["correct"]
    assert not score(EXAM, "It is on 20 November 2026.")["correct"]
    assert not score(EXAM, "20 November, or maybe 27 November.")["correct"]


def test_sessions_are_ingested_in_order():
    bridge = FakeBridge()
    RecallAdapter(bridge).ingest("student_01", build_sessions())
    assert len(bridge.seen) == 30 and bridge.seen == sorted(bridge.seen)


def test_incomplete_bridge_is_reported():
    ready, reason = RecallAdapter(object()).available()
    assert not ready and "ingest_session" in reason
