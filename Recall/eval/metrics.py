"""Metric formulas. Every function returns None when there is nothing to measure."""
from __future__ import annotations

from statistics import mean, median


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def precision_recall_f1(tp: int, fp: int, fn: int) -> tuple[float | None, float | None, float | None]:
    precision, recall = ratio(tp, tp + fp), ratio(tp, tp + fn)
    if precision is None or recall is None:
        return precision, recall, None
    total = precision + recall
    return precision, recall, (2 * precision * recall / total if total else 0.0)


def estimate_tokens(text: str) -> int:
    """Rough estimate of four characters per token."""
    return (len(text) + 3) // 4


def accuracy(records: list[dict], *categories: str) -> float | None:
    chosen = [r for r in records if r["category"] in categories]
    return ratio(sum(r["correct"] for r in chosen), len(chosen))


def summarise(records: list[dict]) -> dict:
    """Aggregate successfully answered questions."""
    precision, recall, f1 = precision_recall_f1(*(sum(r[k] for r in records) for k in ("tp", "fp", "fn")))
    unanswerable = [r for r in records if r["expected_abstention"]]
    answerable = [r for r in records if not r["expected_abstention"]]
    latencies = [r["latency_s"] for r in records]
    return {
        "questions": len(records),
        "answer_correctness": ratio(sum(r["correct"] for r in records), len(records)),
        "recall_accuracy": accuracy(records, "fact_recall", "multi_session"),
        "update_accuracy": accuracy(records, "memory_update", "contradiction"),
        "abstention_accuracy": ratio(sum(r["abstained"] for r in unanswerable), len(unanswerable)),
        "false_abstention_rate": ratio(sum(r["abstained"] for r in answerable), len(answerable)),
        "isolation_accuracy": accuracy(records, "user_isolation"),
        "filtering_accuracy": accuracy(records, "irrelevant_filtering"),
        "precision": precision, "recall": recall, "f1": f1,
        "mean_input_tokens": mean(r["input_tokens"] for r in records) if records else None,
        "mean_output_tokens": mean(r["output_tokens"] for r in records) if records else None,
        "tokens_estimated": any(r["tokens_estimated"] for r in records),
        "mean_latency_s": mean(latencies) if records else None,
        "median_latency_s": median(latencies) if records else None,
    }
