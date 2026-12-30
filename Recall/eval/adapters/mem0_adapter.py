"""Optional external comparison with the hosted Mem0 platform."""
from __future__ import annotations

import importlib.util
import os
import time

from .base import TOP_K, Adapter, namespaced


class Mem0Adapter(Adapter):
    name = "mem0"

    def __init__(self, client: object | None = None) -> None:
        self._client = client

    def available(self) -> tuple[bool, str]:
        if self._client:
            return True, ""
        if importlib.util.find_spec("mem0") is None:
            return False, "package not installed (pip install mem0ai)"
        if not os.getenv("MEM0_API_KEY"):
            return False, "MEM0_API_KEY is not set"
        return True, ""

    @property
    def client(self):
        if self._client is None:
            from mem0 import MemoryClient
            self._client = MemoryClient(api_key=os.environ["MEM0_API_KEY"])
        return self._client

    def ingest(self, user_id: str, sessions: list[dict]) -> None:
        uid = namespaced(user_id)
        self.client.delete_all(user_id=uid)
        for session in sessions:
            self.client.add(session["messages"], user_id=uid)
        if sessions:  # Mem0 processes additions asynchronously
            time.sleep(float(os.getenv("MEM0_WAIT_SECONDS", "30")))

    def retrieve(self, user_id: str, question: str) -> list[str]:
        result = self.client.search(question, filters={"user_id": namespaced(user_id)}, top_k=TOP_K)
        rows = result.get("results", []) if isinstance(result, dict) else result
        return [row["memory"] for row in rows]
