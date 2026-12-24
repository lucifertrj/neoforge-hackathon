# Results on 480 WANDS queries, 42994 products

| Variant | NDCG@10 | Recall@50 | p95 latency (ms) |
|---|---|---|---|
| BM25 | 0.701 | 0.639 | 1 |
| Dense | 0.671 | 0.550 | 94 |
| Hybrid RRF | 0.743 | 0.620 | 88 |
| Hybrid + rerank | 0.755 | 0.620 | 1313 |

## Is the gain over BM25 real? (95% bootstrap interval, NDCG@10)

- Dense: -0.030 (from -0.051 to -0.009)
- Hybrid RRF: +0.042 (from +0.029 to +0.055)
- Hybrid + rerank: +0.055 (from +0.040 to +0.069)

## Where dense wins and where BM25 wins

| Query type | Queries | Dense wins | BM25 wins | Tie | BM25 NDCG | Dense NDCG |
|---|---|---|---|---|---|---|
| Has a number | 44 | 8 | 27 | 9 | 0.687 | 0.556 |
| Words only | 436 | 118 | 192 | 126 | 0.702 | 0.683 |

### Biggest dense wins

- olive green console table: BM25 0.09, dense 1.00
- small curtain rods: BM25 0.06, dense 0.88
- french molding: BM25 0.09, dense 0.83
- palram harmony greenhouses: BM25 0.28, dense 1.00
- china clock: BM25 0.29, dense 1.00
- black fluffy stool: BM25 0.27, dense 0.93
- lowes tile: BM25 0.20, dense 0.85
- wayfair comforters: BM25 0.08, dense 0.71

### Biggest BM25 wins

- kitchen storage shelves: BM25 0.87, dense 0.06
- kelly clarkson light fixtures: BM25 1.00, dense 0.22
- rattan truck: BM25 1.00, dense 0.29
- above toilet cabinet: BM25 0.95, dense 0.27
- trinaic towel rod: BM25 0.86, dense 0.18
- overstreet rustic pub stools: BM25 0.95, dense 0.29
- desk for kids tjat ate 10 year old: BM25 0.79, dense 0.14
- zachary 72.5: BM25 0.62, dense 0.00
