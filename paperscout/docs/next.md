# What a better version would change

## What the first draft planned, and where it stands

The first draft had three approaches: plain RAG, a corrective workflow (Solution A) and a tool-calling agent
(Solution B). Each had a clear weak spot. This is the list we wrote then, and what became of each item.

| Planned | Status |
|---|---|
| Make the agent read both sides of a comparison (`find_paper`, a read per paper, checked in code) | **Done** in Solution C |
| Route each question to the cheapest approach that can answer it (the stretch goal) | **Done** in Solution C, savings measured (README, "What routing saves") |
| Read new papers fully instead of their abstracts | **Done**: `add_paper` downloads, parses and indexes the paper (C, D) |
| Hybrid search: BM25 plus dense, reciprocal rank fusion | **Done** (C, D) |
| A reranker on the top 30 | Not yet |
| Accept a citation only if the agent read that paper | **Done**: unread citations are dropped (C, D) |
| Questions across many papers ("which papers …") | **Done** in Solution D, a knowledge graph with a lookup feedback loop |
| Docling as the default parser | Not yet (see 3) |
| LangGraph for the loop | Not yet (see 4) |
| The full 30-question evaluation | Partly (see 1) |

## Still to do

### 1. The full evaluation

- Grow to the 30 questions the case study asks for: 10 single-fact, 10 comparisons, 10 that need a new paper.
  We have 18 (12 + 6 held-out) plus 6 many-paper questions.
- Hand-score D's answers and the held-out answers, and have a second team member score blind.

### 2. Ideas in the graph, not only names

The graph links papers through the names they mention (benchmarks, methods, datasets, models), so "which papers
use LoCoMo?" works and "which papers forget old memories on purpose?" does not. Next:

- an LLM pass that tags each passage with a few concepts, cached once per paper
- citation edges from each paper's reference list
- a larger collection (a few hundred papers), where a graph matters most

### 3. Better retrieval

- Rerank the top 30 passages with a cross-encoder.
- Docling for every paper. With Docling the baseline reached the right paper on 8 of 12 questions instead of 7, but
  it took 21 minutes for 24 papers. Compare the two parsers on all the question sets.

### 4. LangGraph for the loops

Move B's, C's and D's loops to LangGraph (the case study's stack), with explicit state, retries and a trace for
every node. The rules stay in code.

### 5. A stronger model

Everything was measured with one local 7B model. Run the same questions with a larger model to see how many of the
guards it still needs, and what each version then costs.
