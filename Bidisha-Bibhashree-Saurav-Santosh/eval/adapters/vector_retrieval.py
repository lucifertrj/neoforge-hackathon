"""Approach B: message-level retrieval using the team's vector store."""
from __future__ import annotations

from .base import TOP_K, BridgeAdapter, namespaced


class VectorRetrievalAdapter(BridgeAdapter):
    name = "vector_retrieval"
    required = ("reset_user", "index_messages", "search_messages")

    def ingest(self, user_id: str, sessions: list[dict]) -> None:
        uid = namespaced(user_id)
        self.bridge.reset_user(uid)
        messages = [{"role": m["role"], "text": m["content"], "timestamp": s["timestamp"]}
                    for s in sessions for m in s["messages"]]
        if messages:
            self.bridge.index_messages(uid, messages)

    def retrieve(self, user_id: str, question: str) -> list[str]:
        return [str(x) for x in self.bridge.search_messages(namespaced(user_id), question, TOP_K)]
