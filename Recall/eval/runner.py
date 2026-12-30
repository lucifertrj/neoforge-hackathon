"""Run each approach over the same questions with the same model and prompt."""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, NamedTuple

from . import dataset_loader, longmemeval, metrics
from .adapters import ADAPTERS, Adapter
from .judge import llm_judge, score

log = logging.getLogger("eval")
RESULTS = dataset_loader.ROOT / "results"

PROMPT = """You are a study assistant answering from a student's records only.
Answer briefly with the current fact. Newer records replace older ones; do not mention outdated facts.
If the records do not contain the answer, reply exactly: I don't have that information.

Records:
{context}

Question: {question}"""


class Reply(NamedTuple):
    text: str
    input_tokens: int
    output_tokens: int
    estimated: bool


Model = Callable[[str], Reply]


def gemini_model() -> tuple[Model | None, str]:
    """Build the model from GEMINI_API_KEY and GEMINI_MODEL, or explain why not."""
    key, name = os.getenv("GEMINI_API_KEY"), os.getenv("GEMINI_MODEL")
    if not key or not name:
        return None, "set GEMINI_API_KEY and GEMINI_MODEL"
    try:
        from google import genai
    except ImportError:
        return None, "google-genai is not installed"
    client = genai.Client(api_key=key)

    def call(prompt: str) -> Reply:
        response = client.models.generate_content(model=name, contents=prompt)
        text, usage = response.text or "", response.usage_metadata
        if usage and usage.prompt_token_count is not None:
            return Reply(text, usage.prompt_token_count, usage.candidates_token_count or 0, False)
        return Reply(text, metrics.estimate_tokens(prompt), metrics.estimate_tokens(text), True)

    return call, ""


def _error(exc: Exception) -> str:
    text = f"{type(exc).__name__}: {exc}"
    for name in ("GEMINI_API_KEY", "MEM0_API_KEY"):
        if os.getenv(name):
            text = text.replace(os.environ[name], "***")
    return text[:300]


def _nonempty(text: str) -> str:
    if not text.strip():
        raise RuntimeError("judge returned an empty response")
    return text


def _retry(action: Callable, attempts: int = 3):
    """Retry transient failures such as free-tier rate limits."""
    for attempt in range(attempts):
        try:
            return action()
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(float(os.getenv("EVAL_RETRY_SECONDS", "20")) * (attempt + 1))


def evaluate(adapter: Adapter, sessions: list[dict], questions: list[dict],
             model: Model | None, model_reason: str = "", use_llm_judge: bool = False) -> dict:
    """Evaluate one approach. Failed calls are recorded as errors, never scored."""
    out: dict = {"approach": adapter.name, "status": "NOT RUN", "reason": "",
                 "records": [], "errors": [], "metrics": None, "total_questions": len(questions)}
    ready, reason = adapter.available()
    if not ready:
        out["reason"] = reason
        return out
    # Full history needs no services, so its context size can be measured without a model.
    measure_only = model is None and adapter.name == "full_history"
    if model is None and not measure_only:
        out["reason"] = model_reason
        return out
    try:
        started = time.perf_counter()
        users = {s["user_id"] for s in sessions} | {q["user_id"] for q in questions}
        for user in sorted(users):
            adapter.ingest(user, [s for s in sessions if s["user_id"] == user])
        out["ingest_s"] = time.perf_counter() - started
    except Exception as exc:
        out["reason"] = f"ingestion failed: {_error(exc)}"
        return out

    owners = {s["user_id"] for s in sessions}
    estimates, leaks = [], 0
    for q in questions:
        try:
            started = time.perf_counter()
            context = adapter.retrieve(q["user_id"], q["question"])
            prompt = PROMPT.format(context="\n".join(context) or "(none)", question=q["question"])
            estimates.append(metrics.estimate_tokens(prompt))
            if q["user_id"] not in owners and context:
                leaks += 1
            if measure_only:
                continue
            retrieval = time.perf_counter() - started
            timing: list[float] = []

            def ask() -> Reply:
                begin = time.perf_counter()
                reply = model(prompt)
                timing.append(time.perf_counter() - begin)
                if not reply.text.strip():  # blocked or empty response is a failure, not an answer
                    raise RuntimeError("model returned an empty response")
                return reply

            reply = _retry(ask)
            result = score(q, reply.text)
            if use_llm_judge and not q["expected_abstention"]:
                result["correct"] = _retry(lambda: llm_judge(
                    q["question"], q["expected_answer"], reply.text, lambda p: _nonempty(model(p).text)))
                result.update(tp=0, fp=0, fn=0)  # fact-level counts do not apply
            out["records"].append({
                "question_id": q["question_id"], "category": q["category"], "answer": reply.text,
                "expected_abstention": q["expected_abstention"], **result,
                "input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens,
                "tokens_estimated": reply.estimated, "latency_s": retrieval + timing[-1]})
            time.sleep(float(os.getenv("EVAL_DELAY_SECONDS", "0")))
        except Exception as exc:
            log.warning("%s %s failed: %s", adapter.name, q["question_id"], _error(exc))
            out["errors"].append({"question_id": q["question_id"], "error": _error(exc)})

    out["estimated_context_tokens"] = sum(estimates) / len(estimates) if estimates else None
    out["context_leaks"] = leaks
    if measure_only:
        out["reason"] = f"no answers generated ({model_reason}); context size estimated only"
    elif out["records"]:
        out["status"] = "PARTIAL" if out["errors"] else "OK"
        out["metrics"] = metrics.summarise(out["records"])
    else:
        out["reason"] = "every question failed"
    return out


def _save(suite: str, payload: dict) -> None:
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / "results.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data[suite] = {"run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   "model": os.getenv("GEMINI_MODEL"), **payload}
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def run_synthetic(approaches: list[str], limit: int | None = None) -> None:
    sessions, questions = dataset_loader.load()
    problems = dataset_loader.validate(sessions, questions)
    if problems:
        raise ValueError("invalid dataset: " + "; ".join(problems))
    model, reason = gemini_model()
    questions = questions[:limit]
    runs = []
    for name in approaches:
        log.info("synthetic: %s", name)
        runs.append(evaluate(ADAPTERS[name](), sessions, questions, model, reason))
    _save("synthetic", {"questions": len(questions), "runs": runs})


def run_longmemeval(approaches: list[str], path: Path, limit: int | None = None) -> None:
    try:
        subset = longmemeval.select_subset(longmemeval.load(path))[:limit]
    except (FileNotFoundError, ValueError) as exc:
        log.warning("%s", exc)
        _save("longmemeval", {"blocker": str(exc), "runs": []})
        return
    RESULTS.mkdir(exist_ok=True)
    keys = ("question_id", "question_type", "question", "answer")
    (RESULTS / "longmemeval_subset.json").write_text(
        json.dumps([{k: x[k] for k in keys} for x in subset], indent=2), encoding="utf-8")
    model, reason = gemini_model()
    runs = []
    for name in approaches:
        adapter = ADAPTERS[name]()
        parts = []
        for number, item in enumerate(subset, 1):
            log.info("longmemeval: %s %d/%d", name, number, len(subset))
            sessions, question = longmemeval.convert(item)
            part = evaluate(adapter, sessions, [question], model, reason, use_llm_judge=True)
            parts.append(part)
            if model is None or not adapter.available()[0]:
                break
        records = [r for p in parts for r in p["records"]]
        failed = [f"{p['reason']}" for p in parts if p["reason"]]
        errors = [e for p in parts for e in p["errors"]]
        estimates = [p["estimated_context_tokens"] for p in parts if p.get("estimated_context_tokens")]
        summary = metrics.summarise(records) if records else None
        if summary:  # LLM-judged answers have no fact-level or synthetic-category metrics
            for key in ("precision", "recall", "f1", "recall_accuracy", "update_accuracy"):
                summary[key] = None
        runs.append({
            "approach": name, "metrics": summary, "records": records, "errors": errors,
            "status": "NOT RUN" if not records else "OK" if len(records) == len(subset) else "PARTIAL",
            "reason": failed[0] if failed else "", "total_questions": len(subset),
            "estimated_context_tokens": sum(estimates) / len(estimates) if estimates else None})
    _save("longmemeval", {"questions": len(subset), "judge": "LLM (same model), not the official judge",
                          "runs": runs})
