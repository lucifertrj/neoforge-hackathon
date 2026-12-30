"""Question loading and scoring, shared by the eval scripts."""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
SETS = ("main", "heldout", "graph")
GRAPH_GOLD = HERE / "questions" / "graph_gold.json"


def load_questions(name: str) -> list[dict[str, Any]]:
    path = HERE / "questions" / f"{name}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def normal(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[‐‑‒–—−]", "-", text)
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)  # 1,792 and 1792 are one number
    return re.sub(r"\s+", " ", text)


def contains(text: str, fact: str) -> bool:
    """Substring match that will not find "8" inside "18" or "80"."""
    fact = normal(fact).strip()
    left = r"(?<![\d.,])" if fact[0].isdigit() else r"(?<![a-z])" if len(fact) < 4 else ""
    right = r"(?![\d]|[.,]\d)" if fact[-1].isdigit() else ""
    return re.search(left + re.escape(fact) + right, normal(text)) is not None


def score_facts(q: dict, text: str, refused: bool) -> bool:
    """A proxy for correctness: every required fact is present. Not a judgement of the prose."""
    if q["kind"] == "missing":
        return refused
    return not refused and all(any(contains(text, alt) for alt in group) for group in q["must"])


def broken_rules(r: dict) -> list[str]:
    """Audit one saved answer. Written apart from guardrails.py on purpose, so a bug
    there cannot hide itself here. Graph answers are built by code and are skipped."""
    if r["error"] or r["refused"] or r["route"] == "graph":
        return []
    broken = []
    if r["invalid_citations"]:
        broken.append("cites evidence that does not exist")
    if not r["cited_papers"]:
        broken.append("answers without a citation")
    names = "zero one two three four five six seven eight nine ten eleven twelve".split()
    used = {int(n) for group in re.findall(r"\[([\d, ]+)\]", r["answer"]) for n in re.findall(r"\d+", group)}
    source = r["question"] + " " + " ".join(
        f"{e['title']} {e['section']} {e['text']}" for e in r["evidence"] if e["n"] in used)
    known = set(re.findall(r"\d+(?:\.\d+)?", source.replace(",", "")))
    known |= {str(i) for i, w in enumerate(names) if re.search(rf"\b{w}\b", source, re.I)}
    claim = re.sub(r"\[[\d, ]+\]|^\s*\d+[.)]\s", " ", r["answer"], flags=re.M).replace(",", "")
    if set(re.findall(r"\d+(?:\.\d+)?", claim)) - known:
        broken.append("states a number its sources do not contain")
    return broken


def score_set(predicted: set[str], gold: set[str]) -> float:
    if not predicted and not gold:
        return 1.0
    hit = len(predicted & gold)
    return 2 * hit / (len(predicted) + len(gold))
