# What a better version would change

The first draft had three approaches: plain RAG, a corrective workflow (Solution A) and a tool-calling agent
(Solution B). Each has a clear weak spot, and each item below goes after one of them.

**Status:** items 1, 2, 3 and the hybrid-search half of 4 are now built as Solution C
(`paperscout/solution_c_router_agent.py`); see the README for its results. Still to do: the reranker, Docling as
the default for every paper (5), and items 6 and 7.

Solution D (`paperscout/solution_d_graph_agent.py`) adds a knowledge graph for "which papers ..." questions.
Next steps for it: entities for ideas, not only names (an LLM pass that tags each chunk with a few concepts, cached
once per paper); citation edges from each paper's reference list; and a larger collection (a few hundred papers),
where a graph matters most.

## 1. Make the agent read both sides of a comparison

**Seen in the first run:** asked how EvoMemBench and Evo-Memory differ, Solution B searched once and answered.
It described Evo-Memory only through what the EvoMemBench paper says about it, without reading Evo-Memory itself.

**Change:** add a `find_paper(name)` tool that turns "Evo-Memory" into its arXiv ID. Before the agent answers a
comparison, require one `read_section` call per paper being compared (checked in code, not only asked for in the prompt).

## 2. Route each question to the cheapest approach that can answer it

This is the case study's stretch goal. Single-fact questions rarely need an agent, and plain RAG answers them in one
LLM call. A small router (one cheap LLM call, or rules on words like "differ", "compare" and paper names) sends:

- single-fact questions to plain RAG
- comparisons to the agent
- questions about papers that are not indexed to the agent with `search_arxiv`

We will measure the tokens and seconds this saves against running the agent on everything.

## 3. Read new papers fully instead of their abstracts

At the moment `search_arxiv` returns titles and abstracts only. A better version downloads the paper it chose,
parses it, adds it to the index and then reads the right section, so answers about new papers rest on their full text.

## 4. Better retrieval: hybrid search and a reranker

Paper names and acronyms (H-MEM, MEXTRA, MINJA, PM-Bench) are exact strings that dense embeddings often miss. Changes:

- add BM25 or sparse vectors in Qdrant and merge the two lists with reciprocal rank fusion
- rerank the top 30 with a cross-encoder
- boost chunks whose paper title matches a name in the question

## 5. Docling for every paper

The fallback parser finds headings from font size, so it misses some headings and mixes figure text into the
body. Docling keeps tables and two-column layouts in order. We will compare retrieval hit rate between the two
parsers on the same questions.

## 6. LangGraph for the loop, and checks on citations

- Move Solution B's loop to LangGraph (the case study's stack), with explicit state, retries and a trace for every node.
- Accept a citation only if it points to a passage or section the agent actually retrieved, and drop or flag any
  other. This guards faithfulness.

## 7. A fuller evaluation

- Grow from 12 to the 30 questions the case study asks for (10 single-fact, 10 comparisons, 10 that need a new paper).
- Score answer correctness by hand, and read every agent trace to judge tool choice.
- Report tokens and seconds per question type, so the write-up can say which question types justify the agent's extra calls.
