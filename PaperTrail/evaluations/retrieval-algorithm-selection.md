# Retrieval algorithm selection

PaperTrail uses hybrid reciprocal rank fusion (RRF) for local passage retrieval. It combines dense semantic search with lexical search and then ranks candidates by the reciprocal ranks from both lists. For comparison questions, the agent also tracks paper-level evidence requirements and searches a specific paper when a broad retrieval pass misses it.

## Selection evidence

The supplied `research-paper-assistant` backend includes a retrieval ablation over its 30-question set. Its recorded results were:

| Pipeline | Paper recall@6 | Term coverage | Average latency |
| --- | ---: | ---: | ---: |
| Dense only | 0.909 | 0.821 | 36.1 ms |
| Hybrid RRF | 0.886 | 0.853 | 27.4 ms |
| Hybrid RRF + cross-encoder reranking | 0.818 | 0.840 | 1727.0 ms |

Hybrid RRF is the best fit for the supplied rubric. It is within 0.023 of dense-only paper recall, has the best exact-term coverage and latency, and avoids the reranker's observed loss in paper coverage. That matters for the rubric's high-weight checks for evidence from both papers and relevant passages. The agent's per-paper evidence requirements cover comparison gaps after the initial retrieval pass.

These are the measurements recorded in the supplied backend's `evaluation/results/latest_eval.json`; they are not a fresh run against PaperTrail's own corpus. PaperTrail returns the raw `rrf_score` alongside the normalized `score` so the fused ranking can be inspected in API evidence.

## Run a local comparison

The supplied backend's ablation harness can be run from its project directory with:

```bash
uv run python evaluation/run_eval.py --ablation-only
```

To compare PaperTrail on a labeled question CSV, import it in the app's evaluation view and score each run against the rubric. The current PaperTrail corpus does not include a machine-labeled set for all six rubric criteria, so exact rubric percentages require those labels.

## Explicit paper winner rubric

For two-paper comparisons, the synthesis model scores each paper against the same fixed dimensions, with a citation from that paper for every numeric score:

| Winner dimension | Weight |
| --- | ---: |
| Fit to the question | 30% |
| Method rigor | 25% |
| Evidence strength | 25% |
| Transparency and limitations | 20% |

PaperTrail computes each weighted total from validated scores. A citation only counts when its source belongs to that paper. It selects a winner only when each paper has at least 75% of rubric weight supported and the leading score is at least 0.5 points higher. Otherwise it reports insufficient evidence or no clear winner.

The answer-quality rubric in the supplied screenshots is separate from the paper-selection rubric. Its weights are 25/20/15/15/15/10. The supplied example scores 9, 8.5, 9, 8, 7.5, and 6 produce `(9×0.25)+(8.5×0.20)+(9×0.15)+(8×0.15)+(7.5×0.15)+(6×0.10)=8.225`, displayed as **8.2/10**.

The Evaluation Lab now accepts those six 0–10 ratings per agent answer, displays a weighted score when all six are entered, reports the mean over fully rated questions, and includes the ratings and rubric weights in the JSON export.
