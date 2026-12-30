"""Approach A: the user's whole history as context."""
from __future__ import annotations

from .base import Adapter, namespaced


def format_session(session: dict) -> list[str]:
    return [f"[{session['timestamp']}] {m['role']}: {m['content']}" for m in session["messages"]]


class FullHistoryAdapter(Adapter):
    name = "full_history"

    def __init__(self) -> None:
        self._history: dict[str, list[str]] = {}

    def available(self) -> tuple[bool, str]:
        return True, ""

    def ingest(self, user_id: str, sessions: list[dict]) -> None:
        self._history[namespaced(user_id)] = [line for s in sessions for line in format_session(s)]

    def retrieve(self, user_id: str, question: str) -> list[str]:
        return list(self._history.get(namespaced(user_id), []))
