"""Fine-tune the reranker on the 160 tuning queries. Needs the .venv-train environment.

    python training/reranker.py cv <embedding run, e.g. labels/1.0> <k> <dense weight>
    python training/reranker.py final <config> <embedding run> <k> <dense weight>

As in biencoder.py, the test queries are never read, and every score comes from a fold the
model did not train on. It reorders the top 50 of the out-of-fold hybrid ranking.
"""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from furniture_search.bm25 import BM25Search
from furniture_search.data import ARTIFACTS, load_products, load_qrels, load_queries, split_queries
from furniture_search.engine import RERANK_DEPTH, rrf
from furniture_search.metrics import paired_bootstrap, score_run

BASE = "cross-encoder/ms-marco-MiniLM-L-6-v2"
OUT = ARTIFACTS / "finetune"
STEPS, LR, MAX_LEN, PARTIAL = 500, 3e-5, 160, 0.25
QUERIES_PER_STEP, DOCS_PER_QUERY = 4, 12
CONFIGS = {"text": False, "text+type": True}  # whether the product's type is shown to the reranker

products, qrels, (dev, _) = load_products(), load_qrels(), split_queries()
queries = load_queries().set_index("query_id")["query"]
pids = products.product_id.to_numpy()
row_of = {int(p): i for i, p in enumerate(pids)}
tok = AutoTokenizer.from_pretrained(BASE)


def doc_text(row, with_type):
    kind = ", ".join(products.classes.iloc[row]) if with_type else ""
    return f"{kind}. {products.text.iloc[row]}" if kind else products.text.iloc[row]


def scores_of(model, qs, docs):
    t = tok(qs, docs, padding=True, truncation="only_second", max_length=MAX_LEN, return_tensors="pt").to("cuda")
    return model(**t).logits[:, 0].float()


def candidates(run_name, k, w):
    saved = json.loads((OUT / "cv_runs.json").read_text())
    dense = {int(q): r for f in range(5) for q, r in saved[f"{run_name}/{f}"].items()}
    bm25 = BM25Search(products.text.tolist())
    return {q: [d for d, _ in rrf([[int(pids[i]) for i, _ in bm25.search(queries[q], 100)], dense[q][:100]],
                                  [1 - w, w], k)][:RERANK_DEPTH] for q in dev}


def train(ids, hybrid, with_type, seed=0):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    model = AutoModelForSequenceClassification.from_pretrained(BASE).cuda().train()
    opt = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=0.01)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1, (s + 1) / 40) * 0.5 * (1 + math.cos(math.pi * s / STEPS)))
    scaler, seen, pools = torch.amp.GradScaler(), [], {}
    for q in ids:
        by = {g: [p for p, v in qrels[q].items() if v == g] for g in (1.0, 0.5, 0.0)}
        near = [p for p in hybrid[q] if p in qrels[q]]  # labelled products it will really have to order
        if (by[1.0] or by[0.5]) and len(qrels[q]) > 1:
            pools[q] = by, near
    ids = list(pools)
    take = lambda pool, n: list(rng.choice(pool, min(n, len(pool)), replace=False)) if pool else []
    for step in range(STEPS):
        qs, docs, gains, spans = [], [], [], []
        for q in rng.choice(ids, QUERIES_PER_STEP, replace=False):
            by, near = pools[q]
            mine = take(near, 5) + take(by[1.0], 2) + take(by[0.5], 3) + take(by[0.0], 2)
            mine = list(dict.fromkeys(map(int, mine)))
            mine += [int(pids[i]) for i in rng.integers(0, len(pids), DOCS_PER_QUERY - len(mine))]
            g = [{1.0: 1.0, 0.5: PARTIAL}.get(qrels[q].get(p, 0.0), 0.0) for p in mine]
            if not sum(g):
                continue
            spans.append((len(docs), len(docs) + len(mine)))
            qs += [queries[q]] * len(mine)
            docs += [doc_text(row_of[p], with_type) for p in mine]
            gains += g
        if not spans:
            continue
        with torch.autocast("cuda", torch.float16):
            s = scores_of(model, qs, docs)
            target = torch.tensor(gains, device="cuda")
            loss = sum(-(target[a:b] / target[a:b].sum() * s[a:b].log_softmax(0)).sum() for a, b in spans) / len(spans)
        seen.append(loss.item())
        scaler.scale(loss).backward()
        scaler.unscale_(opt)
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        scaler.step(opt)
        scaler.update()
        opt.zero_grad(set_to_none=True)
        sched.step()
    print(f"  loss {np.mean(seen[:100]):.3f} -> {np.mean(seen[-100:]):.3f}", flush=True)
    return model


@torch.inference_mode()
def rerank(model, ids, hybrid, with_type):
    model.eval()
    out = {}
    for q in ids:
        docs = [doc_text(row_of[p], with_type) for p in hybrid[q]]
        with torch.autocast("cuda", torch.float16):
            s = scores_of(model, [queries[q]] * len(docs), docs).cpu().numpy()
        out[q] = [hybrid[q][i] for i in np.argsort(-s, kind="stable")]
    return out


def show(name, run, against):
    s, b = score_run(run, qrels, dev), score_run(against, qrels, dev)
    print(f"{name:22}", *(f"{m} {np.nanmean(s[m]):.4f}" for m in ("ndcg@10", "ndcg@10_judged_only")),
          "vs hybrid {:+.4f} [{:+.4f}, {:+.4f}]".format(*paired_bootstrap(s["ndcg@10"], b["ndcg@10"])), flush=True)


def cv(run_name, k, w):
    hybrid, t = candidates(run_name, int(k), float(w)), time.time()
    show("hybrid", hybrid, hybrid)
    original = AutoModelForSequenceClassification.from_pretrained(BASE).cuda()
    show("original reranker", rerank(original, dev, hybrid, False), hybrid)
    del original
    folds, saved = np.array_split(np.random.default_rng(5).permutation(dev), 5), {}
    for name, with_type in CONFIGS.items():
        run = {}
        for held in folds:
            held = [int(q) for q in held]
            model = train([q for q in dev if q not in set(held)], hybrid, with_type)
            run |= rerank(model, held, hybrid, with_type)
            del model
            torch.cuda.empty_cache()
        show(name, run, hybrid)
        for blend in (0.5, 0.7):
            show(f"{name}, blend {blend}", {q: [d for d, _ in rrf([hybrid[q], run[q]], [1 - blend, blend], 10)] for q in dev}, hybrid)
        saved[name] = run
    (OUT / "cv_rerank.json").write_text(json.dumps(saved))
    print(f"done in {time.time() - t:.0f}s")


def final(name, run_name, k, w):
    model = train(dev, candidates(run_name, int(k), float(w)), CONFIGS[name])
    model.save_pretrained(OUT / "reranker")
    tok.save_pretrained(OUT / "reranker")
    print("saved", OUT / "reranker")


if __name__ == "__main__":
    {"cv": cv, "final": final}[sys.argv[1]](*sys.argv[2:])
