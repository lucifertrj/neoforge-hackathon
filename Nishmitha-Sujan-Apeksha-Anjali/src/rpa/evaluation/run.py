"""Runs the questions through each way of answering and stores what came back."""

import json
import random
import subprocess
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from ..config import Settings
from ..llm import LLMError, LLMNotConfigured
from ..models import Answer, Result, Usage
from ..router import classify
from ..service import Assistant
from ..trace import Trace
from .questions import Question, Type, fingerprint, matches_fingerprint

Arm = Literal["rag", "agent", "closed_book"]
ARMS: tuple[Arm, ...] = ("rag", "agent", "closed_book")
QUESTIONS = Path("evals/questions.yaml")

_CLOSED_BOOK = """\
Answer the question about a research paper from what you already know. You have no documents and no tools. If you are \
not sure of the answer, set known to false and say so in one sentence."""
_CLOSED_SCHEMA = {
    "type": "object",
    "properties": {"known": {"type": "boolean"}, "answer": {"type": "string"}},
    "required": ["known", "answer"],
    "additionalProperties": False,
}


class Row(BaseModel):
    question_id: str
    type: Type
    arm: Arm
    result: Result | None = None
    error: str = ""

    @property
    def key(self) -> str:
        return f"{self.question_id}/{self.arm}"


class Route(BaseModel):
    question_id: str
    route: str
    usage: Usage
    seconds: float


class Run:
    """A folder with everything one evaluation produced. Each answer is saved as soon as it exists."""

    def __init__(self, folder: Path):
        self.folder = folder

    def start(self, settings: Settings, questions: Path) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        config = {
            "questions": fingerprint(questions),
            "commit": _commit(),
            "settings": settings.model_dump(
                mode="json", exclude={"api_keys", "qdrant_api_key", "qdrant_url", "data_dir", "runs_dir"}
            ),
        }
        path = self.folder / "config.json"
        if path.exists():
            before = json.loads(path.read_text(encoding="utf-8"))
            if matches_fingerprint(questions, before.get("questions")):
                before["questions"] = config["questions"]
            changed = [k for k in config if before.get(k) != config[k]]
            if changed:
                raise ValueError(
                    f"{self.folder} was started with a different {' and '.join(changed)}. "
                    "Use a new folder, so results from two setups are not mixed."
                )
        path.write_text(json.dumps(config, indent=2), encoding="utf-8")

    @property
    def config(self) -> dict[str, object]:
        path = self.folder / "config.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def rows(self) -> list[Row]:
        """The last row for each question and arm: a retry replaces a failure."""
        found = {}
        for line in _lines(self.folder / "answers.jsonl"):
            row = Row.model_validate_json(line)
            found[row.key] = row
        return list(found.values())

    def routes(self) -> dict[str, Route]:
        return {r.question_id: r for r in map(Route.model_validate_json, _lines(self.folder / "routes.jsonl"))}

    def add(self, item: Row | Route) -> None:
        name = "answers.jsonl" if isinstance(item, Row) else "routes.jsonl"
        with (self.folder / name).open("a", encoding="utf-8") as f:
            f.write(item.model_dump_json() + "\n")


def run(
    assistant: Assistant, questions: Iterable[Question], store: Run, arms: Iterable[Arm], done: Callable[[Row], None]
) -> None:
    """One question at a time, so the times mean something. Finished answers are skipped, failures are retried."""
    if assistant.settings.local_only:
        raise ValueError("provider comparisons are disabled in local-only mode")
    arms = list(arms)
    finished = {r.key for r in store.rows() if r.result}
    routed = store.routes()
    for q in questions:
        if q.type == "new_paper" and f"{q.id}/agent" not in finished and "agent" in arms:
            # Otherwise a paper read in an earlier run is already parsed, and the time looks better than it is.
            for paper in q.papers:
                assistant.box.library.forget(paper)
        # Which system goes first is mixed, so neither always meets the colder caches or the busier hour.
        for arm in random.Random(f"order/{q.id}").sample(arms, len(arms)):
            row = Row(question_id=q.id, type=q.type, arm=arm)
            if row.key in finished:
                continue
            try:
                row.result = (
                    closed_book(assistant, q.question) if arm == "closed_book" else assistant.ask(q.question, arm)
                )
            except LLMNotConfigured:
                raise  # every other question would fail the same way
            except Exception as e:
                row.error = str(e) if isinstance(e, LLMError) else f"{type(e).__name__}: {e}"
            store.add(row)
            done(row)
        if q.id not in routed:
            store.add(_route(assistant, q))


def closed_book(assistant: Assistant, question: str) -> Result:
    """No papers at all. Shows which questions the model could answer from its training."""
    s = assistant.settings
    with Trace(question, "closed_book", s.runs_dir, model=s.model) as trace:
        with trace.step("model", "answer") as step:
            reply = assistant.llm.call(
                system=_CLOSED_BOOK,
                messages=[{"role": "user", "content": question}],
                schema=_CLOSED_SCHEMA,
                effort=s.answer_effort,
            )
            step.usage = reply.usage
        data = json.loads(reply.text)
        # Never "answered": that status promises a checked quote, and there is none here.
        answer = Answer(status="unsupported" if data["known"] else "not_found", text=data["answer"], citations=[])
        result = Result(
            run_id=trace.run_id, question=question, mode="closed_book", answer=answer,
            tool_calls=0, seconds=round(trace.worked, 2), usage=trace.usage,
        )  # fmt: skip
        trace.record.result = result
    return result


def _route(assistant: Assistant, q: Question) -> Route:
    with Trace(q.question, "route", assistant.settings.runs_dir, model=assistant.settings.model) as trace:
        route, _ = classify(q.question, assistant.box, assistant.llm, trace)
    return Route(question_id=q.id, route=route, usage=trace.usage, seconds=round(trace.worked, 2))


def _lines(path: Path) -> list[str]:
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line] if path.exists() else []


def _commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
