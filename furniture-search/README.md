# Furniture search that understands what shoppers mean

Case study 1: vector search over 42,994 Wayfair products.

## Team

- Suchit SM
- Shreyesh Donur
- Pragathi Vaikar
- Harika Anilkumar

## Problem statement

A shopper types "small couch for a reading corner" into an online furniture store. Keyword search looks for those exact words and misses a product listed as a "compact loveseat". The task is to build a search service that finds the right products for queries like this, and to prove with numbers that it beats keyword search.

The data is [WANDS](https://github.com/wayfair/WANDS) (MIT licence): 42,994 products, 480 queries and 233,448 human relevance judgements.

## Findings

On 320 queries never used for tuning or training, fine-tuned hybrid search beats keyword search on NDCG@10 by 0.086 (95% interval 0.066 to 0.106).

| Variant | NDCG@10 | Recall@50 | p95 latency |
|---|---|---|---|
| BM25 (baseline) | 0.713 | 0.521 | 1 ms |
| Dense | 0.752 | 0.517 | 93 ms |
| Hybrid | 0.769 | 0.537 | 92 ms |
| Fine-tuned dense | 0.778 | 0.515 | 102 ms |
| Fine-tuned hybrid | 0.799 | 0.542 | 91 ms |
| **Fine-tuned hybrid + synonyms (what the page uses)** | **0.801** | **0.542** | not timed |
| Fine-tuned hybrid + reranker | 0.788 | 0.542 | 1,640 ms |

Latency is end to end on a laptop CPU, one query at a time, including embedding the query. Normal desktop apps were open.

- Fine-tuning adds +0.030 NDCG@10 to hybrid search (+0.019 to +0.042). It helps 83 queries by more than 0.05 and hurts 32. Counting only products that people labelled, the gain is +0.019 (+0.011 to +0.029).
- The Recall@50 gain over BM25, +0.021, is not conclusive (-0.001 to +0.042).
- The reranker no longer helps: -0.012 on top of the fine-tuned model (-0.025 to +0.002), and it takes about 40 times as long. The API still offers it (`mode=rerank`), but the page does not.
- The synonym list makes no measurable difference overall (+0.001, -0.000 to +0.004), because it changes only 5 of the 480 queries. It is there for searches the labelled queries barely cover, such as "small couch".

### Where each search wins

| Query type | Queries | BM25 | Final search | Gain |
|---|---|---|---|---|
| Descriptive and other | 226 | 0.700 | 0.799 | +0.099 |
| Contains a number or size | 27 | 0.654 | 0.726 | +0.072 |
| Contains a rare word, such as a product name or typo | 67 | 0.783 | 0.837 | +0.054 |

By more than 0.05, fine-tuned dense search beats BM25 on 128 queries and loses on 64. The final search wins on 141 and loses on 39. Dense search wins on "olive green console table" (1.00 against 0.09); BM25 wins on the product name "malachi sled" (0.93 against 0.49).

Full tables, query types and examples are in [results/report.md](results/report.md). Per-query scores are in [results/per_query.csv](results/per_query.csv).

## Run it

Tested on Windows with Python 3.12. You also need [uv](https://docs.astral.sh/uv/), Git and Node.js. Run these in this folder:

```powershell
git clone https://github.com/wayfair/WANDS.git data/WANDS
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
.venv/Scripts/python.exe scripts/embed.py
npm --prefix web install
npm --prefix web run build
.venv/Scripts/python.exe -m uvicorn furniture_search.api:app --port 8017
```

Then open http://localhost:8017. Embedding takes about 45 minutes on a CPU (16 products per second on the test laptop) and can be stopped and resumed. For a DirectX 12 GPU, install `onnxruntime-directml` in place of `onnxruntime` in a separate environment and set `USE_GPU=1`; an RTX 3050 laptop took under 10 minutes.

Reproduce the numbers:

```powershell
.venv/Scripts/python.exe scripts/run_searches.py
.venv/Scripts/python.exe scripts/run_searches.py dense_ft hybrid_ft hybrid_ft_syn rerank_ft rerank_ft_syn
.venv/Scripts/python.exe scripts/latency.py
.venv/Scripts/python.exe scripts/report.py
.venv/Scripts/python.exe -m pytest
```

## How it works

- **Text**: product name plus description, the same for every variant.
- **BM25**: `bm25s` with English stemming, k1=1.2, b=0.75.
- **Dense**: `BAAI/bge-small-en-v1.5` through FastEmbed. The query is compared with all 42,994 product vectors in memory, which is exact and takes about 10 ms. BGE expects an instruction in front of each query and FastEmbed does not add it. Adding it raised dev NDCG@10 from 0.638 to 0.716.
- **Fine-tuning**: the dense model is trained further on the labels of the 160 tuning queries, then its weights are averaged half and half with the original's. That setting was chosen by five-fold cross-validation inside the tuning queries, where it gained +0.031, and the test queries were scored once afterwards. A second recipe that also used unlabelled catalogue text was stopped before it finished, for time.
- **Hybrid**: weighted reciprocal rank fusion of the top 100 from each side, dense weight 0.6, with k=10 for the original model and k=60 for the fine-tuned one.
- **Synonyms**: hybrid search adds the catalogue's word next to the shopper's, using [synonyms.txt](furniture_search/synonyms.txt). "small couch" becomes "small couch or loveseat". BM25 and dense modes do not use it, so they stay clean baselines.
- **Reranker**: `ms-marco-MiniLM-L-6-v2` on the top 50.
- **Filters**: product class, minimum rating and maximum width, applied inside each retriever before ranking.

### Fine-tune the model

Without this step everything runs on the original model, because the trained weights (133 MB) are not in the repository. It needs an NVIDIA GPU; on an RTX 3050 laptop, training took 4 minutes and re-embedding under 4.

```powershell
uv venv --python 3.12 .venv-train
uv pip install --python .venv-train/Scripts/python.exe -r requirements-train.txt
.venv-train/Scripts/python.exe training/biencoder.py final labels 0.5
.venv-train/Scripts/python.exe training/export.py model
.venv/Scripts/python.exe scripts/embed.py tuned
```

Search then uses the fine-tuned model by itself. Set `EMBEDDER=base` to go back. `training/biencoder.py cv` followed by `training/tune_fusion.py` repeats the cross-validation, which takes about 40 minutes. `training/reranker.py` is an untested script for fine-tuning the reranker; none of the results here use it.

### Web page

React, TypeScript and Vite in `web/`, with hand-written CSS, served by FastAPI. The dataset has no pictures, so results show a stock photo of the same type of product, in the same colour where there is one, and say that it is only an example. The 58 photos (5 MB) are in `web/public/photos`, downloaded from Unsplash by `scripts/get_photos.py`; they are under the free Unsplash licence. Sizes, colours and materials come from the dataset's feature text and are not used for search.

### Qdrant

Search does not need Qdrant, because an exact in-memory comparison is faster at this size. To use it anyway, set `QDRANT_URL` for a server or `USE_QDRANT=1` for the embedded version, and run `scripts/build_index.py` first. Embedded Qdrant gave the same top 50 on 98 of 100 test queries and took about 830 ms per search. The server path has not been tested.

### Edit the synonyms

Add a line such as `small couch = loveseat` to [synonyms.txt](furniture_search/synonyms.txt) and restart the server. `scripts/check_synonyms.py` shows how many of the top 10 have the added word, before and after, for every line. It takes about two minutes.

## How it is measured

- NDCG@10 covers 319 of the 320 test queries, because one has no relevant product.
- 160 queries were used for tuning and 320 for the reported results, with a fixed random split.
- Gains are Exact 1, Partial 0.5, Irrelevant 0. Where duplicate labels disagree (14 pairs), the higher one is used.
- Recall@50 counts Exact matches only, over the 244 test queries that have any. Many queries have more than 50, so the report also gives a capped version.
- The synonym pairs were chosen from word counts in the catalogue and checked without relevance labels, then scored once on the test queries and not changed afterwards. Two affected test queries, "day bed indian" and "donaldson teak couch", had already appeared in an earlier report, so those gains are not fully blind.
- Unlabelled products count as irrelevant. Between 83% and 89% of each variant's top 10 is labelled. The report also scores labelled products only.
- Five test queries are nearly the same as a tuning query, such as "dark gray dresser" and "gray dresser". Without them, fine-tuning still gains +0.028 (+0.017 to +0.039).

## Known limits

- **The example in the brief returns loveseats only through the synonym list.** With it, 6 of the top 10 for "small couch for a reading corner" are loveseats by name or type, and all 10 for plain "small couch"; without it, neither search returns any. Fine-tuning did not teach the model the link: the first loveseat ranks 284th in fine-tuned dense search, against 82nd with the original model.
  - The list covers only the phrases in it. "small grey couch" does not match "small couch", so it adds "sofa" and not "loveseat".
  - Tried and rejected: adding product class or category to the embedded text, and three other embedding models (MiniLM, Arctic small, BGE base). On a 415-product sample, the best result for this query was BGE base, with the first loveseat at 23rd.
  - Fine-tuning does not fix this by itself, because none of the 160 tuning queries mentions a couch, sofa or loveseat.
- **Query types are a heuristic.** Common brand names land in the "other" group.
- The reranker was scored on the GPU and timed on the CPU. The two round differently, which can swap near-tied products, so compare runs made on the same one.
