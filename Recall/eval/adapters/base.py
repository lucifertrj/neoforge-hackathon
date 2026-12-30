"""Adapter interface. Adapters only supply context; the runner generates every answer."""
from __future__ import annotations

import importlib
import os
from abc import ABC, abstractmethod
from types import ModuleType

EVAL_PREFIX = "eval__"
TOP_K = 8


def namespaced(user_id: str) -> str:
    """Keep evaluation data apart from real users' memories."""
    return user_id if user_id.startswith(EVAL_PREFIX) else EVAL_PREFIX + user_id


class Adapter(ABC):
    name: str = ""

    @abstractmethod
    def available(self) -> tuple[bool, str]:
        """(can run, reason when it cannot)."""

    @abstractmethod
    def ingest(self, user_id: str, sessions: list[dict]) -> None:
        """Replace this user's evaluation data with the given sessions."""

    @abstractmethod
    def retrieve(self, user_id: str, question: str) -> list[str]:
        """Context lines for one question, limited to this user."""


class BridgeAdapter(Adapter):
    """Connects to teammates' code through a small module (default: eval_bridge.py)."""

    required: tuple[str, ...] = ()

    def __init__(self, bridge: ModuleType | object | None = None) -> None:
        self.bridge, self.reason = bridge, ""
        module = os.getenv("RECALL_BRIDGE", "eval_bridge")
        if bridge is None:
            try:
                self.bridge = importlib.import_module(module)
            except Exception as exc:  # teammate code may fail for many reasons at import
                self.reason = f"cannot import '{module}' ({type(exc).__name__}: {exc}); see eval/README.md"

    def available(self) -> tuple[bool, str]:
        if self.bridge is None:
            return False, self.reason
        missing = [n for n in self.required if not callable(getattr(self.bridge, n, None))]
        return (not missing, f"bridge is missing: {', '.join(missing)}" if missing else "")
