"""What a running server needs beyond answering: a spending limit, a log, and old traces removed."""

import hashlib
import json
import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .trace import is_run_id, load

log = logging.getLogger("rpa")


class DailyBudget:
    """Money spent since midnight UTC. Counted step by step, so failed and unfinished questions count too."""

    def __init__(self, limit: float, runs_dir: Path, now: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.limit, self._now, self._lock = limit, now, threading.Lock()
        self._day, self._spent = now().date(), 0.0
        if limit:  # after a restart, carry on from what today's traces cost
            for path in runs_dir.glob(f"{self._day:%Y%m%d}-*.json"):
                try:
                    record = load(path.stem, runs_dir)
                except (OSError, ValueError):
                    continue
                self._spent += sum(s.usage.cost_usd for s in record.steps) if record else 0

    def add(self, dollars: float) -> None:
        with self._lock:
            self._roll()
            self._spent += dollars

    def wait(self) -> int:
        """Seconds until questions are taken again, or 0 if they are taken now."""
        with self._lock:
            self._roll()
            if not self.limit or self._spent < self.limit:
                return 0
            now = self._now()
            midnight = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), UTC)
            return max(1, round((midnight - now).total_seconds()))

    def _roll(self) -> None:
        if (today := self._now().date()) != self._day:
            self._day, self._spent = today, 0.0


def prune(runs_dir: Path, days: int) -> int:
    """Deletes traces older than `days`. Touches nothing that is not a trace."""
    if not days or not runs_dir.is_dir():
        return 0
    cutoff = time.time() - days * 86400
    removed = 0
    for path in runs_dir.glob("*.json"):
        if not is_run_id(path.stem):
            continue
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except FileNotFoundError:
            continue
        except OSError as exc:
            event("trace_removal_failed", logging.WARNING, error=type(exc).__name__)
    return removed


def prune_daily(runs_dir: Path, days: int, stop: threading.Event) -> None:
    while True:
        if removed := prune(runs_dir, days):
            event("traces_removed", count=removed)
        if stop.wait(86400):
            return


def event(name: str, level: int = logging.INFO, **fields: object) -> None:
    """One JSON object per line. Never pass a question or an answer: logs travel further than traces."""
    at = datetime.now(UTC).isoformat(timespec="milliseconds")
    log.log(level, json.dumps({"at": at, "event": name, **fields}, default=str))


def key_name(token: str) -> str:
    """Tells keys apart in the log without revealing them."""
    return hashlib.sha256(token.encode()).hexdigest()[:8] if token else ""
