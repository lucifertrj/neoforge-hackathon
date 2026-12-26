"""Scoring by hand. The scorer sees the question, the gold answer, and the answers in random order, unlabelled."""

import json
import random
from pathlib import Path

from pydantic import BaseModel, Field

from .questions import Question
from .run import Arm, Row, Run

MEANING = {2: "right and complete", 1: "partly right", 0: "wrong, or no answer"}


class Mark(BaseModel):
    score: int = Field(ge=0, le=2)
    note: str = ""


class ToolMark(BaseModel):
    sensible: bool
    note: str = ""


class Scores(BaseModel):
    questions: str = ""  # fingerprint of the question file these scores belong to
    answers: dict[str, Mark] = {}  # "F01/agent"
    tools: dict[str, ToolMark] = {}  # question ID


def load(run: Run) -> Scores:
    path = run.folder / "scores.json"
    return Scores.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else Scores()


def save(run: Run, scores: Scores) -> None:
    path: Path = run.folder / "scores.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(scores.model_dump(), indent=1), encoding="utf-8")
    tmp.replace(path)


def queue(
    questions: list[Question], rows: list[Row], scores: Scores, arms: set[Arm], seed: str
) -> list[tuple[Question, Row]]:
    """What is left to score. Questions are shuffled, and so are the answers within one, always the same way for
    one run: stopping and coming back does not reveal which answer came from where."""
    by_key = {r.key: r for r in rows}
    shuffled = sorted(questions, key=lambda q: random.Random(f"{seed}/{q.id}").random())
    out = []
    for q in shuffled:
        order = sorted(arms)
        random.Random(f"{seed}/{q.id}/arms").shuffle(order)
        for arm in order:
            row = by_key.get(f"{q.id}/{arm}")
            if row and row.result and row.key not in scores.answers:
                out.append((q, row))
    return out
