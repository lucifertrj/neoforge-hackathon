# Recall evaluation report
## Overview
Run at 2026-12-23T18:01:42+00:00 with model none.
- full_history: **NOT RUN**, 0/28 answered, 0 errors. no answers generated (set GEMINI_API_KEY and GEMINI_MODEL); context size estimated only Estimated prompt tokens: 1118.
- vector_retrieval: **NOT RUN**, 0/28 answered, 0 errors. cannot import 'eval_bridge' (ImportError: team files missing from project root: memory_engine.py, memory_store.py); see eval/README.md
- recall_memory: **NOT RUN**, 0/28 answered, 0 errors. cannot import 'eval_bridge' (ImportError: team files missing from project root: memory_engine.py, memory_store.py); see eval/README.md
- mem0: **NOT RUN**, 0/28 answered, 0 errors. package not installed (pip install mem0ai)

## Dataset
30 fictional sessions for `student_01` (August to October 2026) and 28 questions, 4 per category.
The story covers recursion, loops, functions, SQL, databases, machine learning, exam and career
plans, changing preferences, temporary details and small talk. `student_02` has no sessions and is
used to test isolation. The data is hand-written and small, so it is a smoke test, not a benchmark.

## Methodology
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

## Baseline comparison
Not measured.

## Memory recall results
Not measured.

## Update results
Not measured.

## Abstention results
Not measured.

## Token usage
Not measured.

## Latency
Not measured.

## Charts
Answer correctness: no chart, no measured data.

Memory recall accuracy: no chart, no measured data.

Update accuracy: no chart, no measured data.

Abstention accuracy: no chart, no measured data.

![Estimated prompt tokens per question (no model calls)](figures/token_consumption.png)

Mean response latency (seconds): no chart, no measured data.

## LongMemEval results (separate from synthetic)
NOT RUN. data/longmemeval_s_cleaned.json not found. Download it from https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/main/longmemeval_s_cleaned.json

## Limitations
- The synthetic set is small and hand-written by the team being evaluated.
- Phrase matching can misjudge unusual wording or negations; read the answers in results.json.
- One run per question; model output and network latency vary.
- Precision covers only annotated forbidden facts, not every possible false statement.
- Approaches using teammates' code are only as faithful as the bridge module connecting them.

## Conclusion
No answers have been measured, so no approach can be ranked.
