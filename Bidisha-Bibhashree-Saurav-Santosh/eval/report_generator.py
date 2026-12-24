"""CSV, Markdown reports and charts, built only from results.json."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .dataset_loader import DESCRIPTION

# (file name, title, metric keys)
CHARTS = [
    ("approach_comparison", "Answer correctness", ["answer_correctness"]),
    ("memory_recall", "Memory recall accuracy", ["recall_accuracy"]),
    ("update_accuracy", "Update accuracy", ["update_accuracy"]),
    ("abstention_accuracy", "Abstention accuracy", ["abstention_accuracy"]),
    ("token_consumption", "Mean input tokens per question", ["mean_input_tokens"]),
    ("response_latency", "Mean response latency (seconds)", ["mean_latency_s"]),
]
COLUMNS = ["answer_correctness", "recall_accuracy", "update_accuracy", "abstention_accuracy",
           "false_abstention_rate", "isolation_accuracy", "filtering_accuracy", "precision",
           "recall", "f1", "mean_input_tokens", "mean_output_tokens", "mean_latency_s"]

METHOD = """## Methodology
Every approach gets the same questions, model and prompt; only the retrieved context differs.
Synthetic answers are scored by deterministic phrase matching. LongMemEval answers are judged by
the same LLM, which is not the official judge. Failed calls are listed as errors and excluded from
scores, so compare approaches only when their answered counts match.

## Metric definitions
- Answer correctness: correct answers / answered questions.
- Recall accuracy: correct / answered, fact recall and multi-session questions.
- Update accuracy: correct / answered, update and contradiction questions.
- Abstention accuracy: abstained / unanswerable questions. False abstention rate: abstained / answerable.
- Isolation and filtering accuracy: correct / answered in those categories.
- Precision = TP/(TP+FP), Recall = TP/(TP+FN), F1 = 2PR/(P+R). TP is an expected fact present in the
  answer, FN an expected fact absent, FP an annotated forbidden fact present.
- Tokens: reported by the API; marked estimated (characters / 4) otherwise.
- Latency: retrieval plus generation, excluding ingestion and retry waits.
"""

LIMITATIONS = """## Limitations
- The synthetic set is small and hand-written by the team being evaluated.
- Phrase matching can misjudge unusual wording or negations; read the answers in results.json.
- One run per question; model output and network latency vary.
- Precision covers only annotated forbidden facts, not every possible false statement.
- Approaches using teammates' code are only as faithful as the bridge module connecting them.
"""


def _fmt(value) -> str:
    if value is None:
        return "n/a"
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def _table(runs: list[dict], keys: list[str]) -> str:
    head = "| Metric | " + " | ".join(r["approach"] for r in runs) + " |\n"
    head += "|---" * (len(runs) + 1) + "|\n"
    return head + "".join(
        f"| {k} | " + " | ".join(_fmt((r["metrics"] or {}).get(k)) for r in runs) + " |\n" for k in keys)


def _status(suite: dict) -> str:
    lines = []
    for r in suite["runs"]:
        line = (f"- {r['approach']}: **{r['status']}**, {len(r['records'])}/{r['total_questions']} "
                f"answered, {len(r['errors'])} errors. {r['reason']}")
        if r.get("estimated_context_tokens"):
            line += f" Estimated prompt tokens: {r['estimated_context_tokens']:.0f}."
        if r.get("context_leaks") is not None and r["status"] != "NOT RUN":
            line += f" Cross-user context leaks: {r['context_leaks']}."
        lines.append(line)
    return "\n".join(lines) or f"NOT RUN. {suite.get('blocker', '')}"


def _charts(suite: dict, folder: Path) -> list[str]:
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.png"):
        old.unlink()
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return ["Charts skipped: matplotlib is not installed."]
    notes = []
    for name, title, (key,) in CHARTS:
        data = {r["approach"]: r["metrics"][key] for r in suite.get("runs", [])
                if r["metrics"] and r["metrics"].get(key) is not None}
        label = title
        if not data and name == "token_consumption":
            data = {r["approach"]: r["estimated_context_tokens"] for r in suite.get("runs", [])
                    if r.get("estimated_context_tokens")}
            label = "Estimated prompt tokens per question (no model calls)"
        if not data:
            notes.append(f"{title}: no chart, no measured data.")
            continue
        fig, axis = plt.subplots(figsize=(7, 4))
        bars = axis.bar(list(data), list(data.values()), color="#5b5bd6")
        axis.bar_label(bars, fmt="%.2f")
        axis.set_title(label)
        axis.spines[["top", "right"]].set_visible(False)
        axis.margins(y=0.15)
        fig.tight_layout()
        fig.savefig(folder / f"{name}.png", dpi=150)
        plt.close(fig)
        notes.append(f"![{label}](figures/{name}.png)")
    return notes


def generate(results_dir: Path) -> None:
    source = results_dir / "results.json"
    if not source.exists():
        raise FileNotFoundError("no results yet; run: python evaluation.py run --suite all")
    data = json.loads(source.read_text(encoding="utf-8"))
    empty = {"runs": [], "blocker": "suite has not been run"}
    synthetic, official = data.get("synthetic", empty), data.get("longmemeval", empty)

    with (results_dir / "results.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["suite", "approach", "status", "answered", "estimated_prompt_tokens", *COLUMNS])
        for suite, content in data.items():
            for r in content["runs"]:
                writer.writerow([suite, r["approach"], r["status"], len(r["records"]),
                                 r.get("estimated_context_tokens"),
                                 *((r["metrics"] or {}).get(k) for k in COLUMNS)])

    charts = _charts(synthetic, results_dir / "figures")
    measured = [r for r in synthetic["runs"] if r["metrics"]]
    if measured:
        best = "; ".join(f"{r['approach']} {r['metrics']['answer_correctness']:.0%} "
                         f"({len(r['records'])} answered)" for r in measured)
        conclusion = f"Measured answer correctness: {best}. Small differences are not significant."
    else:
        conclusion = "No answers have been measured, so no approach can be ranked."

    def bench(content: dict) -> str:
        text = _status(content) + "\n"
        if any(r["metrics"] for r in content["runs"]):
            text += "\n" + _table(content["runs"], ["answer_correctness", "abstention_accuracy",
                                                    "mean_input_tokens", "mean_latency_s"])
        return text

    runs = synthetic["runs"]
    section = lambda title, keys: f"## {title}\n" + (_table(runs, keys) if measured else "Not measured.\n")
    report = "\n".join([
        "# Recall evaluation report",
        "## Overview", f"Run at {synthetic.get('run_at', 'n/a')} with model {synthetic.get('model') or 'none'}.",
        _status(synthetic), "",
        DESCRIPTION.replace("# Synthetic dataset", "## Dataset"),
        METHOD,
        section("Baseline comparison", COLUMNS),
        section("Memory recall results", ["recall_accuracy", "recall", "f1"]),
        section("Update results", ["update_accuracy"]),
        section("Abstention results", ["abstention_accuracy", "false_abstention_rate"]),
        section("Token usage", ["mean_input_tokens", "mean_output_tokens", "tokens_estimated"]),
        section("Latency", ["mean_latency_s", "median_latency_s"]),
        "## Charts", "\n\n".join(charts), "",
        "## LongMemEval results (separate from synthetic)", bench(official),
        LIMITATIONS, "## Conclusion", conclusion, ""])
    (results_dir / "EVALUATION_REPORT.md").write_text(report, encoding="utf-8")

    benchmark = "\n".join([
        "# LongMemEval-S subset", f"Run at {official.get('run_at', 'n/a')}.",
        "Selection: the first 4 non-abstention questions by question_id in each type, plus the first "
        "4 abstention questions. IDs and ground truth are saved in longmemeval_subset.json.", "",
        bench(official), "These subset figures are not comparable with published full-benchmark scores.", ""])
    (results_dir / "benchmark_report.md").write_text(benchmark, encoding="utf-8")
