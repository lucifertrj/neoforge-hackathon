"""Run every system on the same questions and save answers, traces, tokens and seconds.

    python -m evals.run --run first
    python -m evals.run --run first --sets main --systems baseline c --limit 3

Finished questions are skipped, so an interrupted run can continue. An error is saved
as a failed answer and counts against the system. Use --retry-errors to try those again.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import asdict
from datetime import datetime, timezone

from cite_scout.config import ROOT, Settings
from cite_scout.context import Context
from cite_scout.library import find_papers
from cite_scout.systems import SYSTEMS

from .common import RESULTS, SETS, load_questions


def run_one(question: dict, system: str, ctx: Context) -> dict:
    ctx.start()
    record = {"id": question["id"], "system": system, "kind": question["kind"],
              "question": question["question"]}
    try:
        a = SYSTEMS[system](question["question"], ctx)
        asked = {p.paper_id for _, p in find_papers(question["question"], ctx.papers)}
        named = {p.paper_id for _, p in find_papers(a.text, ctx.papers)}
        named |= {p.paper_id for p in ctx.papers if p.paper_id in a.text or p.title in a.text}
        record |= {"answer": a.text, "refused": a.refused, "route": a.route, "error": None,
                   "cited_papers": sorted({e.paper_id for e in a.cited}),
                   "seen_papers": sorted({e.paper_id for e in a.evidence}),
                   "named_papers": sorted(named - asked),
                   "invalid_citations": a.invalid_citations,
                   "evidence": [asdict(e) for e in a.evidence]}
        # "Could not reach arXiv" must not pass for "this paper does not exist".
        offline = [t["error"] for t in ctx.trace.steps if t["step"].startswith("arxiv") and "error" in t]
        if offline:
            record["error"] = f"arXiv unreachable: {offline[0]}"
    except Exception as e:  # one crash must not end the run, and must not be hidden either
        record |= {"answer": "", "refused": False, "route": "error", "error": f"{type(e).__name__}: {e}",
                   "cited_papers": [], "seen_papers": [], "named_papers": [],
                   "invalid_citations": [], "evidence": []}
    t = ctx.trace
    record |= {"prompt_tokens": t.prompt_tokens, "completion_tokens": t.completion_tokens,
               "tokens": t.prompt_tokens + t.completion_tokens, "seconds": round(t.seconds, 2),
               "network_seconds": round(ctx.arxiv.network_seconds, 2), "trace": t.steps}
    return record


def quick_sample(questions: list[dict]) -> list[dict]:
    """The first 2 questions of each kind, or the first 4 citation questions."""
    taken: dict[str, int] = {}
    out = []
    for q in questions:
        taken[q["kind"]] = taken.get(q["kind"], 0) + 1
        if taken[q["kind"]] <= (4 if q["kind"] == "graph" else 2):
            out.append(q)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--run", default="latest", help="name of the results folder")
    parser.add_argument("--sets", nargs="+", default=list(SETS), choices=SETS)
    parser.add_argument("--systems", nargs="+", default=list(SYSTEMS), choices=list(SYSTEMS))
    parser.add_argument("--limit", type=int, help="only the first N questions of each set")
    parser.add_argument("--quick", action="store_true",
                        help="small balanced sample: 2 main questions of each kind and 4 citation questions")
    parser.add_argument("--retry-errors", action="store_true")
    args = parser.parse_args()

    s = Settings()
    ctx = Context.open(s)
    ctx.llm.chat([{"role": "user", "content": "Reply with the word ready."}])  # load the model first
    folder = RESULTS / args.run
    folder.mkdir(parents=True, exist_ok=True)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                            capture_output=True, text=True).stdout.strip()
    info = {"model": s.llm_model, "provider": s.llm_provider, "embedder": ctx.retriever.base.embedder.name,
            "papers": len(ctx.papers), "chunks": len(ctx.retriever.base.chunks),
            "top_k": s.top_k, "rrf_k": s.rrf_k, "dense_weight": s.dense_weight, "pool": s.pool,
            "bm25_k1": s.bm25_k1, "bm25_b": s.bm25_b, "num_ctx": s.llm_num_ctx, "quick": args.quick}
    info_path = folder / "run.json"
    if info_path.exists():
        old = json.loads(info_path.read_text())
        if any(old.get(k) != v for k, v in info.items()):
            raise SystemExit(f"Run '{args.run}' used other settings. Pick a new --run name.")
    else:
        info_path.write_text(json.dumps(
            info | {"commit": commit, "started": datetime.now(timezone.utc).isoformat()}, indent=1))

    if args.quick:
        args.sets = [name for name in args.sets if name != "heldout"]
    for name in args.sets:
        # One system at a time. Model servers reuse a prompt they have just read, so running
        # C and D back to back on one question would make the second look faster than it is.
        for system in args.systems:
            if args.quick and name == "graph" and system == "c0":
                continue  # the same lane as C for these questions
            questions = load_questions(name)
            for q in quick_sample(questions) if args.quick else questions[:args.limit]:
                path = folder / name / system / f"{q['id']}.json"
                if path.exists():
                    failed = json.loads(path.read_text(encoding="utf-8"))["error"]
                    if not (failed and args.retry_errors):
                        continue
                record = run_one(q, system, ctx)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
                note = record["error"] or ("refused" if record["refused"] else "answered")
                print(f"{name}/{q['id']} {system:<8} {record['seconds']:>6.1f}s "
                      f"{record['tokens']:>6} tok  {note}", flush=True)
    print(f"\nSaved to {folder}. Next: python -m evals.report --run {args.run}")


if __name__ == "__main__":
    main()
