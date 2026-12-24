"""Fine-tune the embedding model on the 160 tuning queries. Needs the .venv-train environment.

    python training/biencoder.py cv      5-fold cross-validation inside the tuning queries
    python training/biencoder.py final   train on all 160 with the chosen settings

The 320 test queries are never read here. Settings are compared only on folds the model
did not train on, including the fusion weights, because a model looks far too good on
the queries it has already seen.
"""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from transformers import AutoModel, AutoTokenizer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from furniture_search.data import ARTIFACTS, load_products, load_qrels, load_queries, split_queries
from furniture_search.metrics import ndcg, recall

BASE = "BAAI/bge-small-en-v1.5"
PREFIX = "Represent this sentence for searching relevant passages: "  # same as furniture_search.dense
OUT = ARTIFACTS / "finetune"
DEVICE = "cuda"
STEPS, LR, TEMP, PARTIAL = 400, 2e-5, 0.03, 0.25
QUERIES_PER_STEP, DOCS_PER_QUERY = 8, 8
CONFIGS = {"labels": 0.0, "labels+catalogue": 0.3}  # weight of the label-free catalogue task
ALPHAS = (0.5, 1.0)  # share of the tuned weights when blended with the original ones

products, qrels, (dev, _) = load_products(), load_qrels(), split_queries()
queries = load_queries().set_index("query_id")["query"]
texts, classes = products.text.tolist(), products.classes.tolist()
row_of = {int(p): i for i, p in enumerate(products.product_id)}
pids = products.product_id.to_numpy()
tok = AutoTokenizer.from_pretrained(BASE)


def encode(model, batch, max_len):
    t = tok(batch, padding=True, truncation=True, max_length=max_len, return_tensors="pt").to(DEVICE)
    return F.normalize(model(**t).last_hidden_state[:, 0].float(), dim=-1)


@torch.inference_mode()
def encode_all(model, batch, max_len=256, size=128):
    model.eval()
    order = np.argsort([len(t) for t in batch], kind="stable")
    out = np.zeros((len(batch), 384), np.float32)
    for s in range(0, len(order), size):
        idx = order[s:s + size]
        with torch.autocast(DEVICE, torch.float16):
            out[idx] = encode(model, [batch[i] for i in idx], max_len).cpu().numpy()
    return out


class Sampler:
    """Every query is equally likely, however many labels it has."""

    def __init__(self, ids, rng):
        self.rng, self.ids = rng, ids
        self.rows, self.own_classes = {}, {}
        for q in ids:
            by = {g: [row_of[p] for p, v in qrels[q].items() if v == g] for g in (1.0, 0.5, 0.0)}
            self.rows[q] = by
            best = by[1.0] or by[0.5]
            self.own_classes[q] = {c for r in best for c in classes[r]}
        self.ids = [q for q in ids if self.rows[q][1.0] or self.rows[q][0.5]]
        self.by_class = {}
        for i, cs in enumerate(classes):
            for c in cs:
                self.by_class.setdefault(c, []).append(i)
        self.class_names = [c for c, r in self.by_class.items() if len(r) >= 20]

    def take(self, pool, n):
        return list(self.rng.choice(pool, min(n, len(pool)), replace=False)) if pool else []

    def labelled(self):
        qs = self.rng.choice(self.ids, QUERIES_PER_STEP, replace=False)
        docs = []
        for q in qs:
            by = self.rows[q]
            mine = self.take(by[1.0], 2)
            mine += self.take(by[0.5], 5 - len(mine))
            mine += self.take(by[0.0], DOCS_PER_QUERY - len(mine))
            docs += mine + list(self.rng.integers(0, len(texts), DOCS_PER_QUERY - len(mine)))
        docs = list(dict.fromkeys(map(int, docs)))
        gain, keep = torch.zeros(len(qs), len(docs)), torch.ones(len(qs), len(docs), dtype=torch.bool)
        for a, q in enumerate(qs):
            for b, d in enumerate(docs):
                g = qrels[q].get(int(pids[d]))
                if g is None:  # never reviewed: ignore it if it could plausibly be a match
                    keep[a, b] = not (self.own_classes[q] & set(classes[d]))
                else:
                    gain[a, b] = {1.0: 1.0, 0.5: PARTIAL, 0.0: 0.0}[g]
        return [PREFIX + queries[q] for q in qs], [texts[d] for d in docs], gain, keep

    def catalogue(self):
        """Half product name -> description, half class name -> product. Uses no labels."""
        names = self.rng.choice(self.class_names, 12, replace=False)
        rows = [int(self.rng.choice(self.by_class[c])) for c in names]
        qs, docs = [], []
        for n, (c, r) in enumerate(zip(names, rows)):
            desc = products.product_description.iloc[r]
            swap = n % 2 and len(desc) > 80
            qs.append(PREFIX + (products.product_name.iloc[r] if swap else c.lower()))
            docs.append(desc if swap else texts[r])
        keep = torch.tensor([[a == b or not (set(classes[rows[a]]) & set(classes[rows[b]]))
                              for b in range(len(rows))] for a in range(len(rows))])
        return qs, docs, torch.eye(len(rows)), keep


def loss_of(model, batch):
    qs, docs, gain, keep = batch
    scores = encode(model, qs, 48) @ encode(model, docs, 128).T / TEMP
    scores = scores.masked_fill(~keep.to(DEVICE), -1e4)
    target = gain.to(DEVICE)
    return -(target / target.sum(1, keepdim=True) * scores.log_softmax(1)).sum(1).mean()


def train(ids, catalogue_weight, seed=0):
    torch.manual_seed(seed)
    model = AutoModel.from_pretrained(BASE).to(DEVICE).train()
    sampler = Sampler(ids, np.random.default_rng(seed))
    opt = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=0.01)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1, (s + 1) / 40) * 0.5 * (1 + math.cos(math.pi * s / STEPS)))
    scaler, seen = torch.amp.GradScaler(), []
    for step in range(STEPS):
        with torch.autocast(DEVICE, torch.float16):
            loss = loss_of(model, sampler.labelled())
        seen.append(loss.item())
        scaler.scale(loss).backward()  # two backward passes keep the peak memory down
        if catalogue_weight:
            with torch.autocast(DEVICE, torch.float16):
                extra = catalogue_weight * loss_of(model, sampler.catalogue())
            scaler.scale(extra).backward()
        scaler.unscale_(opt)
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        scaler.step(opt)
        scaler.update()
        opt.zero_grad(set_to_none=True)
        sched.step()
        if step % 100 == 99:
            print(f"  step {step + 1} loss {np.mean(seen[-100:]):.3f}", flush=True)
    return model


def blend(model, alpha):
    base = AutoModel.from_pretrained(BASE).state_dict()
    mixed = {k: (alpha * v.cpu() + (1 - alpha) * base[k]) if v.is_floating_point() else v
             for k, v in model.state_dict().items()}
    out = AutoModel.from_pretrained(BASE)
    out.load_state_dict(mixed)
    return out.to(DEVICE)


def rank(model, ids):
    docs = torch.from_numpy(encode_all(model, texts))
    q = torch.from_numpy(encode_all(model, [PREFIX + queries[i] for i in ids]))
    top = (q @ docs.T).topk(200).indices.numpy()
    return {i: [int(pids[r]) for r in row] for i, row in zip(ids, top)}


def show(name, run):
    n = [v for q in run if (v := ndcg(run[q], qrels[q])) is not None]
    j = [v for q in run if (v := ndcg(run[q], qrels[q], judged_only=True)) is not None]
    r = [v for q in run if (v := recall(run[q], qrels[q])) is not None]
    print(f"{name:34} ndcg@10 {np.mean(n):.4f}  labelled only {np.mean(j):.4f}  recall@50 {np.mean(r):.4f}", flush=True)


def cv():
    folds = np.array_split(np.random.default_rng(5).permutation(dev), 5)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "cv_runs.json"
    runs = json.loads(path.read_text()) if path.exists() else {}
    t = time.time()
    if "base" not in runs:
        runs["base"] = rank(AutoModel.from_pretrained(BASE).to(DEVICE), dev)
        show("base", runs["base"])
        path.write_text(json.dumps(runs))
    for name, weight in CONFIGS.items():
        for f, held in enumerate(folds):
            if f"{name}/1.0/{f}" in runs:
                continue
            print(f"{name}, fold {f}, {time.time() - t:.0f}s", flush=True)
            held = [int(q) for q in held]
            model = train([q for q in dev if q not in set(held)], weight)
            for a in ALPHAS:
                runs[f"{name}/{a}/{f}"] = rank(model if a == 1 else blend(model, a), held)
            path.write_text(json.dumps(runs))
            del model
            torch.cuda.empty_cache()
        for a in ALPHAS:
            show(f"{name}, blend {a}", {int(q): r for f in range(5) for q, r in runs[f"{name}/{a}/{f}"].items()})
    print(f"done in {time.time() - t:.0f}s")


def final(name, alpha):
    model = blend(train(dev, CONFIGS[name]), float(alpha))
    model.save_pretrained(OUT / "model")
    tok.save_pretrained(OUT / "model")
    print("saved", OUT / "model")


if __name__ == "__main__":
    if sys.argv[1] == "speed":
        torch.cuda.set_per_process_memory_fraction(0.7)
        m = AutoModel.from_pretrained(BASE).to(DEVICE)
        t = time.time()
        encode_all(m, texts[:4000])
        print(f"encode {4000 / (time.time() - t):.0f} docs/s")
        del m
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
        STEPS, t = 30, time.time()
        train(dev, 0.3)
        print(f"train {30 / (time.time() - t):.1f} steps/s, peak {torch.cuda.max_memory_allocated() / 1e9:.2f} GB")
    elif sys.argv[1] == "cv":
        cv()
    else:
        final(*sys.argv[2:])
