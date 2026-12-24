# Furniture search that understands what shoppers mean

Case study 1. Product search on the Wayfair WANDS dataset (42,994 products, 480 queries, 233,448 human judgements).
It compares BM25 keyword search, dense search, hybrid search (reciprocal rank fusion) and hybrid plus a reranker.
No LLM and no API key.

## Team
- Chaitanya R (1BM24AD014)
- P Shwetha (1BM24AD037)
- Samanvita S (1BM24AD054)

## Run it (Python 3.10+ and Git)

    python -m venv .venv
    .venv\Scripts\activate          # Mac/Linux: source .venv/bin/activate
    pip install -r requirements.txt
    git clone --depth 1 https://github.com/wayfair/WANDS.git data/WANDS
    streamlit run app.py

The first start downloads the models and embeds every product, which takes a while on a laptop.
It is saved in `data/embeddings.npy`, so later starts skip that step.

    pytest
    python -m furniture_search.evaluate    # writes results/report.md

Qdrant runs inside Python by default. To use a server, set `QDRANT_URL=http://localhost:6333`.

## Results

| Variant | NDCG@10 | Recall@50 | p95 latency (ms) |
|---|---|---|---|
| BM25 | 0.701 | 0.639 | 1 |
| Dense | 0.671 | 0.550 | 94 |
| Hybrid RRF | 0.743 | 0.620 | 88 |
| Hybrid + rerank | 0.755 | 0.620 | 1313 |

- Hybrid + reranker beats BM25 by 0.055 NDCG@10 (95% interval 0.040 to 0.069).
- Dense search alone is worse than BM25 (-0.030). The gain comes from combining the two.
- BM25 is especially stronger on queries with numbers (sizes, model numbers).
- Hybrid finds slightly fewer Exact products in the top 50 than BM25 (0.620 vs 0.639). It orders the top 10 better.
- The reranker adds a little quality (0.743 to 0.755) but p95 goes from 88 ms to 1313 ms. Without it is the better choice for a live shop.

Full split of wins and losses: `results/report.md`. Latency was measured on an 8-core machine with local Qdrant.
The run used the fp32 ONNX copy of bge-small; FastEmbed's own download is a different build, so scores may differ slightly.

## How it works
1. Product text is the name plus the description.
2. BM25 (our own code, with stemming) is the baseline.
3. `bge-small-en-v1.5` embeddings are stored in Qdrant.
4. Keyword and dense rankings are merged with reciprocal rank fusion.
5. Filters on class and rating, and a cross-encoder reranker on the top 50.

## Metrics
- NDCG@10 with Exact = 1, Partial = 0.5, Irrelevant = 0. Unjudged products count as 0.
- Recall@50: Exact products found, out of at most 50. Queries with no Exact product are skipped.
- p95 latency per query.

`Code_Explanation.pdf` explains the code line by line.

WANDS is by Wayfair, MIT licence.
