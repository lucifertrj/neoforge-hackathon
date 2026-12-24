"""Write, load and validate the synthetic dataset."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .dataset_source import build_questions, build_sessions
from .judge import contains

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CATEGORIES = {"fact_recall", "multi_session", "memory_update", "contradiction",
              "abstention", "user_isolation", "irrelevant_filtering"}

DESCRIPTION = """# Synthetic dataset
30 fictional sessions for `student_01` (August to October 2026) and 28 questions, 4 per category.
The story covers recursion, loops, functions, SQL, databases, machine learning, exam and career
plans, changing preferences, temporary details and small talk. `student_02` has no sessions and is
used to test isolation. The data is hand-written and small, so it is a smoke test, not a benchmark.
"""


def generate(data_dir: Path = DATA, overwrite: bool = False) -> list[Path]:
    """Write the dataset; never replace a teammate's non-empty file unless asked."""
    data_dir.mkdir(parents=True, exist_ok=True)
    files = {"conversations.json": json.dumps(build_sessions(), indent=2),
             "test_questions.json": json.dumps(build_questions(), indent=2),
             "dataset_description.md": DESCRIPTION}
    written = []
    for name, text in files.items():
        path = data_dir / name
        current = path.read_text(encoding="utf-8").strip() if path.exists() else ""
        if current and current != text.strip() and not overwrite:
            raise FileExistsError(f"{path} already has content. Use --overwrite to replace it.")
        path.write_text(text, encoding="utf-8")
        written.append(path)
    return written


def load(data_dir: Path = DATA) -> tuple[list[dict], list[dict]]:
    read = lambda name: json.loads((data_dir / name).read_text(encoding="utf-8"))
    return read("conversations.json"), read("test_questions.json")


def validate(sessions: list[dict], questions: list[dict]) -> list[str]:
    """Return a list of problems; empty means valid."""
    errors: list[str] = []
    if len(sessions) != 30:
        errors.append(f"expected 30 sessions, found {len(sessions)}")
    by_id = {s.get("session_id"): s for s in sessions}
    if len(by_id) != len(sessions):
        errors.append("duplicate session_id")
    for s in sessions:
        if not {"session_id", "user_id", "timestamp", "messages"} <= s.keys() or not s.get("messages"):
            errors.append(f"bad session {s.get('session_id')}")
    if not errors:
        stamps = [datetime.fromisoformat(s["timestamp"]) for s in sessions]
        if stamps != sorted(stamps):
            errors.append("sessions are not chronological")
    seen: set[str] = set()
    required = {"question_id", "user_id", "question", "expected_answer", "expected_facts",
                "category", "supporting_session_ids", "answerable", "expected_abstention"}
    for q in questions:
        qid = q.get("question_id", "?")
        missing = required - q.keys()
        if missing:
            errors.append(f"{qid}: missing {sorted(missing)}")
            continue
        if qid in seen:
            errors.append(f"{qid}: duplicate id")
        seen.add(qid)
        if q["category"] not in CATEGORIES:
            errors.append(f"{qid}: unknown category")
        if q["answerable"] == q["expected_abstention"]:
            errors.append(f"{qid}: answerable and expected_abstention disagree")
        support = [by_id.get(i) for i in q["supporting_session_ids"]]
        if None in support or any(s["user_id"] != q["user_id"] for s in support if s):
            errors.append(f"{qid}: supporting session missing or owned by another user")
            continue
        text = " ".join(m["content"] for s in support for m in s["messages"])
        # Status words ("mastered", "no") are judgements, so only check concrete facts.
        if q["answerable"] and q["category"] not in {"memory_update", "contradiction"}:
            for fact in q["expected_facts"]:
                if not contains(text, fact):
                    errors.append(f"{qid}: '{fact}' is not supported by its sessions")
    missing_categories = CATEGORIES - {q.get("category") for q in questions}
    if missing_categories:
        errors.append(f"no questions for {sorted(missing_categories)}")
    return errors
