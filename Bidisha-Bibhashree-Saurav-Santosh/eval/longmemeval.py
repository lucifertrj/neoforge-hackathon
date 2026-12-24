"""Loader and reproducible subset selection for the official LongMemEval-S file."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

URL = ("https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/"
       "resolve/main/longmemeval_s_cleaned.json")
REQUIRED = {"question_id", "question_type", "question", "answer", "question_date",
            "haystack_session_ids", "haystack_dates", "haystack_sessions"}


def is_abstention(item: dict) -> bool:
    return item["question_id"].endswith("_abs")


def select_subset(items: list[dict], per_type: int = 4, abstentions: int = 4) -> list[dict]:
    """First N by question_id in each type, plus N abstention questions."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for item in sorted(items, key=lambda x: x["question_id"]):
        groups["abstention" if is_abstention(item) else item["question_type"]].append(item)
    return [x for name in sorted(groups)
            for x in groups[name][:abstentions if name == "abstention" else per_type]]


def load(path: Path) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Download it from {URL}")
    items = json.loads(path.read_text(encoding="utf-8"))
    for item in items:
        if not REQUIRED <= item.keys():
            raise ValueError(f"record missing {sorted(REQUIRED - item.keys())}")
    return items


def _iso(date: str) -> str:
    """'2023/04/10 (Mon) 23:07' -> ISO 8601."""
    return datetime.strptime(re.sub(r"\s*\(\w+\)", "", date), "%Y/%m/%d %H:%M").isoformat()


def convert(item: dict) -> tuple[list[dict], dict]:
    """Turn one record into (sessions, question). Each record has its own user."""
    user = f"lme_{item['question_id']}"
    sessions = [
        {"session_id": sid, "user_id": user, "timestamp": _iso(date),
         "messages": [{"role": t["role"], "content": t["content"]} for t in turns]}
        for sid, date, turns in zip(item["haystack_session_ids"], item["haystack_dates"],
                                    item["haystack_sessions"])]
    sessions.sort(key=lambda s: s["timestamp"])
    question = {
        "question_id": item["question_id"], "user_id": user,
        "question": f"(Asked on {item['question_date']}) {item['question']}",
        "expected_answer": str(item["answer"]), "expected_facts": [], "forbidden_facts": [],
        "category": "abstention" if is_abstention(item) else item["question_type"],
        "expected_abstention": is_abstention(item)}
    return sessions, question
