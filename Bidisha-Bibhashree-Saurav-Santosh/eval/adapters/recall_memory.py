"""Approach C: Recall's extracted and updated facts."""
from __future__ import annotations

from .base import TOP_K, BridgeAdapter, namespaced


class RecallAdapter(BridgeAdapter):
    name = "recall_memory"
    required = ("reset_user", "ingest_session", "search_facts")

    def ingest(self, user_id: str, sessions: list[dict]) -> None:
        uid = namespaced(user_id)
        self.bridge.reset_user(uid)
        for session in sessions:  # order matters: later sessions update earlier facts
            self.bridge.ingest_session(uid, {**session, "user_id": uid})

    def retrieve(self, user_id: str, question: str) -> list[str]:
        return [str(x) for x in self.bridge.search_facts(namespaced(user_id), question, TOP_K)]
