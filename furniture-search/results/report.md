# Results on the 320 test queries

| Variant | NDCG@10 | Recall@50 | Recall@50, capped | Labelled in top 10 | NDCG@10, labelled only | p50 latency | p95 latency |
|---|---|---|---|---|---|---|---|
| BM25 (baseline) | 0.713 | 0.521 | 0.651 | 83% | 0.807 | 0.6 ms | 1.1 ms |
| Dense | 0.752 | 0.517 | 0.654 | 85% | 0.831 | 34.9 ms | 93.4 ms |
| Hybrid | 0.769 | 0.537 | 0.674 | 87% | 0.841 | 35.9 ms | 91.6 ms |
| Hybrid + reranker | 0.771 | 0.537 | 0.674 | 86% | 0.858 | 1371.8 ms | 1566.0 ms |
| Hybrid + synonyms | 0.770 | 0.537 | 0.674 | 87% | 0.841 | - ms | - ms |
| Hybrid + synonyms + reranker | 0.772 | 0.537 | 0.674 | 86% | 0.858 | - ms | - ms |
| Fine-tuned dense | 0.778 | 0.515 | 0.656 | 87% | 0.847 | 36.6 ms | 101.9 ms |
| Fine-tuned hybrid | 0.799 | 0.542 | 0.685 | 89% | 0.860 | 35.3 ms | 90.7 ms |
| Fine-tuned hybrid + synonyms | 0.801 | 0.542 | 0.684 | 89% | 0.860 | - ms | - ms |
| Fine-tuned hybrid + reranker | 0.788 | 0.542 | 0.685 | 87% | 0.860 | 1354.2 ms | 1640.3 ms |
| Fine-tuned hybrid + synonyms + reranker | 0.788 | 0.542 | 0.684 | 87% | 0.860 | - ms | - ms |

NDCG@10 covers 319 queries; Recall@50 covers the 244 with at least one Exact match.

## Differences between variants, with 95% confidence intervals

| Comparison | NDCG@10 | NDCG@10, labelled only | Recall@50 |
|---|---|---|---|
| Dense vs BM25 (baseline) | +0.039 [+0.016, +0.064] | +0.023 [+0.005, +0.042] | -0.004 [-0.030, +0.022] |
| Hybrid vs BM25 (baseline) | +0.055 [+0.037, +0.075] | +0.033 [+0.021, +0.045] | +0.016 [-0.001, +0.034] |
| Hybrid + reranker vs BM25 (baseline) | +0.058 [+0.038, +0.079] | +0.051 [+0.036, +0.066] | +0.016 [-0.001, +0.034] |
| Hybrid + synonyms vs BM25 (baseline) | +0.057 [+0.038, +0.076] | +0.033 [+0.022, +0.045] | +0.016 [-0.001, +0.034] |
| Hybrid + synonyms + reranker vs BM25 (baseline) | +0.058 [+0.038, +0.080] | +0.050 [+0.036, +0.066] | +0.016 [-0.001, +0.034] |
| Fine-tuned dense vs BM25 (baseline) | +0.065 [+0.042, +0.090] | +0.039 [+0.022, +0.058] | -0.006 [-0.033, +0.020] |
| Fine-tuned hybrid vs BM25 (baseline) | +0.086 [+0.066, +0.106] | +0.053 [+0.038, +0.069] | +0.021 [-0.001, +0.042] |
| Fine-tuned hybrid + synonyms vs BM25 (baseline) | +0.087 [+0.068, +0.108] | +0.053 [+0.038, +0.069] | +0.021 [-0.001, +0.042] |
| Fine-tuned hybrid + reranker vs BM25 (baseline) | +0.074 [+0.053, +0.096] | +0.053 [+0.037, +0.070] | +0.021 [-0.001, +0.042] |
| Fine-tuned hybrid + synonyms + reranker vs BM25 (baseline) | +0.075 [+0.054, +0.097] | +0.053 [+0.037, +0.069] | +0.021 [-0.001, +0.042] |
| Hybrid vs Dense | +0.016 [+0.007, +0.025] | +0.010 [+0.000, +0.020] | +0.020 [+0.003, +0.038] |
| Hybrid + reranker vs Hybrid | +0.003 [-0.011, +0.016] | +0.017 [+0.008, +0.027] | -0.000 [-0.000, +0.000] |
| Hybrid + synonyms vs Hybrid | +0.001 [-0.000, +0.003] | +0.000 [-0.001, +0.001] | +0.000 [-0.001, +0.001] |
| Hybrid + synonyms + reranker vs Hybrid + reranker | +0.000 [-0.000, +0.002] | -0.000 [-0.001, +0.000] | +0.000 [-0.001, +0.001] |
| Fine-tuned hybrid + synonyms vs Fine-tuned hybrid | +0.001 [-0.000, +0.004] | +0.001 [-0.000, +0.002] | -0.000 [-0.001, +0.000] |
| Fine-tuned hybrid + synonyms + reranker vs Fine-tuned hybrid + reranker | +0.001 [-0.001, +0.002] | -0.000 [-0.001, +0.000] | -0.000 [-0.001, +0.000] |
| Fine-tuned dense vs Dense | +0.026 [+0.015, +0.038] | +0.016 [+0.007, +0.025] | -0.002 [-0.018, +0.013] |
| Fine-tuned hybrid vs Hybrid | +0.030 [+0.019, +0.042] | +0.019 [+0.011, +0.029] | +0.005 [-0.010, +0.017] |
| Fine-tuned hybrid + reranker vs Hybrid + reranker | +0.016 [+0.009, +0.024] | +0.002 [-0.003, +0.007] | +0.005 [-0.010, +0.017] |
| Fine-tuned hybrid + reranker vs Fine-tuned hybrid | -0.012 [-0.025, +0.002] | +0.000 [-0.008, +0.008] | +0.000 [+0.000, +0.000] |

## By query type (mean NDCG@10)

| Type | Queries | BM25 (baseline) | Dense | Hybrid | Hybrid + reranker | Hybrid + synonyms | Hybrid + synonyms + reranker | Fine-tuned dense | Fine-tuned hybrid | Fine-tuned hybrid + synonyms | Fine-tuned hybrid + reranker | Fine-tuned hybrid + synonyms + reranker |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| number or size | 27 | 0.654 | 0.674 | 0.701 | 0.771 | 0.701 | 0.771 | 0.696 | 0.726 | 0.726 | 0.782 | 0.782 |
| other (mostly descriptive) | 226 | 0.700 | 0.741 | 0.759 | 0.756 | 0.759 | 0.756 | 0.777 | 0.798 | 0.799 | 0.776 | 0.776 |
| rare word (product name or typo) | 67 | 0.783 | 0.823 | 0.830 | 0.823 | 0.834 | 0.825 | 0.816 | 0.833 | 0.837 | 0.830 | 0.833 |

## Queries the synonym list changes (NDCG@10)

5 of 480 queries, 5 of them in the test set.

| Query | Set | Added | Hybrid | With synonyms | Reranked | With synonyms |
|---|---|---|---|---|---|---|
| toddler couch fold out | test | sofa | 0.56 | 0.62 | 0.59 | 0.59 |
| love seat wide faux leather tuxedo arm sofa | test | loveseat | 0.80 | 0.93 | 0.82 | 0.87 |
| donaldson teak couch | test | sofa | 0.84 | 1.00 | 1.00 | 1.00 |
| chaise lounge couch | test | sofa | 0.94 | 0.85 | 1.00 | 0.94 |
| day bed indian | test | daybed | 0.77 | 0.86 | 0.66 | 0.83 |

## Dense vs BM25, query by query

By more than 0.05, dense wins 120, BM25 wins 75, 124 are within 0.05.

**Biggest dense wins**

| Query | Type | BM25 | Dense | Hybrid |
|---|---|---|---|---|
| day bed indian | rare word (product name or typo) | 0.08 | 1.00 | 0.77 |
| olive green console table | other (mostly descriptive) | 0.09 | 1.00 | 0.93 |
| small curtain rods | other (mostly descriptive) | 0.06 | 0.85 | 0.81 |
| palram harmony greenhouses | other (mostly descriptive) | 0.27 | 1.00 | 0.70 |
| black frame 22 x 36 | number or size | 0.23 | 0.91 | 0.82 |
| black fluffy stool | other (mostly descriptive) | 0.29 | 0.91 | 0.56 |
| donaldson teak couch | rare word (product name or typo) | 0.39 | 0.93 | 0.84 |
| oliver parsons | other (mostly descriptive) | 0.00 | 0.53 | 0.41 |
| lowes tile | other (mostly descriptive) | 0.25 | 0.78 | 0.77 |
| china clock | other (mostly descriptive) | 0.48 | 1.00 | 0.87 |

**Biggest BM25 wins**

| Query | Type | BM25 | Dense | Hybrid |
|---|---|---|---|---|
| rattan truck | other (mostly descriptive) | 1.00 | 0.00 | 0.14 |
| bathroom vanity knobs | other (mostly descriptive) | 0.80 | 0.14 | 0.27 |
| zachary 72.5 | number or size | 0.56 | 0.00 | 0.19 |
| dark gray dresser | other (mostly descriptive) | 0.62 | 0.10 | 0.21 |
| desk for kids tjat ate 10 year old | number or size | 0.79 | 0.29 | 0.64 |
| brush nickel faucet bathroom | other (mostly descriptive) | 0.76 | 0.26 | 0.53 |
| outdoor sectional dining | other (mostly descriptive) | 0.60 | 0.11 | 0.28 |
| led 60 | number or size | 0.90 | 0.44 | 0.69 |
| beds that have leds | other (mostly descriptive) | 1.00 | 0.54 | 0.86 |
| chair and a half recliner | other (mostly descriptive) | 0.45 | 0.00 | 0.12 |
