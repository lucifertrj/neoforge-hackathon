"""A record of every step of every run, written even when the run fails."""

import re
import secrets
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .models import Passage, Result, Usage

_RUN_ID = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{8}$")


class Step(BaseModel):
    i: int
    kind: str  # model, tool, grade, rewrite, verify, repair, route
    name: str
    at: float  # seconds since the run began
    seconds: float = 0.0
    input: dict[str, Any] = {}
    output: dict[str, Any] = {}
    usage: Usage = Usage()
    error: str = ""


class TraceRecord(BaseModel):
    run_id: str
    question: str
    mode: str
    started: str
    model: str = ""
    owner: str = ""
    steps: list[Step] = []
    evidence: list[Passage] = []
    result: Result | None = None
    error: str = ""


class Trace:
    def __init__(
        self,
        question: str,
        mode: str,
        runs_dir: Path,
        *,
        model: str = "",
        on_step: Callable[[Step], None] | None = None,
        on_start: Callable[[Step], None] | None = None,
    ):
        now = datetime.now(UTC)
        run_id = f"{now:%Y%m%d-%H%M%S}-{secrets.token_hex(4)}"
        self.record = TraceRecord(
            run_id=run_id, question=question, mode=mode, model=model, started=now.isoformat(timespec="seconds")
        )
        self._dir, self._on_step, self._on_start, self._t0 = runs_dir, on_step, on_start, time.monotonic()

    def __enter__(self) -> "Trace":
        return self

    def __exit__(self, _: object, error: BaseException | None, __: object) -> None:
        if error is not None:
            self.record.error = f"{type(error).__name__}: {error}"
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._dir / f"{self.record.run_id}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(self.record.model_dump_json(indent=1), encoding="utf-8")
        tmp.replace(path)

    @property
    def run_id(self) -> str:
        return self.record.run_id

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self._t0

    @property
    def worked(self) -> float:
        """Seconds spent on the question, without waits for the model provider's rate limit."""
        return self.elapsed - self.usage.waited_s

    @property
    def usage(self) -> Usage:
        return sum((s.usage for s in self.record.steps), Usage())

    @property
    def tool_calls(self) -> int:
        return sum(s.kind == "tool" for s in self.record.steps)

    @contextmanager
    def step(self, kind: str, name: str, /, **inputs: Any) -> Iterator[Step]:
        s = Step(i=len(self.record.steps) + 1, kind=kind, name=name, at=round(self.elapsed, 2), input=inputs)
        self.record.steps.append(s)
        if self._on_start:
            self._on_start(s)
        try:
            yield s
        except Exception as e:
            s.error = f"{type(e).__name__}: {e}"
            s.usage = getattr(e, "usage", s.usage)
            raise
        finally:
            s.seconds = round(self.elapsed - s.at, 2)
            if self._on_step:
                self._on_step(s)


def is_run_id(text: str) -> bool:
    return bool(_RUN_ID.match(text))


def load(run_id: str, runs_dir: Path) -> TraceRecord | None:
    if not is_run_id(run_id):  # run IDs arrive from URLs
        return None
    path = runs_dir / f"{run_id}.json"
    try:
        return TraceRecord.model_validate_json(path.read_bytes())
    except FileNotFoundError:  # retention may have removed the trace during lookup
        return None
