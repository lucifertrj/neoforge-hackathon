"""Deterministic answer scoring, plus an optional LLM judge for free-text benchmarks."""
from __future__ import annotations

import re
from typing import Callable

ABSTAIN_PATTERN = re.compile(
    r"(don[’']t|do not|does not|doesn[’']t) (have|know|contain)|no (information|record|mention)|"
    r"(haven[’']t|have not|hasn[’']t|not) (been )?(told|shared|mentioned|provided)|"
    r"not enough information|(cannot|can[’']t|unable to) (find|determine|answer|tell)",
    re.IGNORECASE)


def contains(text: str, fact: str) -> bool:
    """True if any '|' alternative of the fact starts a word in the text.

    Numbers and very short words must also end there ('20' is not in '2026', 'no' is not in 'now').
    """
    for alt in fact.split("|"):
        end = r"(?!\w)" if alt[-1].isdigit() or len(alt) <= 3 else ""
        if re.search(rf"(?<!\w){re.escape(alt)}{end}", text, re.IGNORECASE):
            return True
    return False


def abstained(answer: str) -> bool:
    return bool(ABSTAIN_PATTERN.search(answer))


def score(question: dict, answer: str) -> dict:
    """Score one answer against expected and forbidden facts."""
    found = sum(contains(answer, f) for f in question["expected_facts"])
    leaked = sum(contains(answer, f) for f in question.get("forbidden_facts", []))
    did_abstain = abstained(answer)
    if question["expected_abstention"]:
        correct = did_abstain and leaked == 0
    else:
        correct = found == len(question["expected_facts"]) and leaked == 0 and not did_abstain
    return {"correct": correct, "abstained": did_abstain, "tp": found,
            "fn": len(question["expected_facts"]) - found, "fp": leaked}


def llm_judge(question: str, gold: str, answer: str, generate: Callable[[str], str]) -> bool:
    """Ask a model whether the answer matches the reference. Not deterministic."""
    verdict = generate(
        "Does the response agree with the reference answer? Reply with only YES or NO.\n"
        f"Question: {question}\nReference: {gold}\nResponse: {answer}")
    return verdict.strip().upper().startswith("YES")
