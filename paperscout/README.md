# PaperScout: a research paper assistant that decides where to look

Case study 3 of the NeoForge hackathon: agentic RAG over research papers.

A student asks, "How do these two papers differ in the way they evaluate agent memory?" One search over text
chunks rarely answers that. PaperScout answers questions about a set of arXiv papers, with references to the paper
and section it used, and compares four ways of doing it on the same questions.

**Team:** `<TEAM NAME>` (Dashrath H S and `<TEAMMATE NAME>`)

> **Status:** the baseline (plain RAG), two first solution approaches (A, B), and Solution C, the agent version
> built from what A and B got wrong. Measured on 12 questions plus 6 held-out questions.

## What is in here

| Approach | File | How it works |
|---|---|---|
| **Baseline: plain RAG** | `paperscout/baseline.py` | One retrieval (top 5 passages), one LLM answer that must cite each passage it uses. |
| **Solution A: corrective RAG workflow** | `paperscout/solution_a_corrective.py` | A fixed pipeline. Retrieve 8, the LLM grades which passages are relevant, rewrite the query once if fewer than 2 are, answer, and search arXiv when the indexed papers do not cover the question. The code chooses every step. |
| **Solution B: tool-calling agent** | `paperscout/solution_b_agent.py` | The LLM chooses the next step itself from three tools: `search_index(query)`, `read_section(paper_id, section)` and `search_arxiv(query)`. At most 5 tool calls; every step is saved to `evals/traces/`. |
| **Solution C: router + guarded agent** | `paperscout/solution_c_router_agent.py` | A router (code) finds the papers the question names. A single-fact question goes to plain RAG. A comparison or a question about a missing paper goes to an agent with five tools, adding `find_paper(name)`, `find_on_arxiv(name)` and `add_paper(arxiv_id)` (download, parse and index a new paper on the spot). **Guards in code:** the agent may not answer until it has read from every paper the question is about; citations of papers it never read are dropped. Hybrid search (BM25 + dense with reciprocal rank fusion) under everything. |

Shared pieces:

- `fetch_papers.py` downloads 24 arXiv papers on **memory in LLM agents** through the arXiv API (3 seconds between requests, as the API terms ask).
- `parse.py` turns each PDF into Markdown and cuts it into chunks of about 300 words. Every chunk keeps its **paper ID, title and section name**. Reference lists and acknowledgements are left out.
  - `--parser docling` uses Docling, the case study's choice.
  - `--parser pymupdf` is a fast fallback with no models to download. It finds headings from font size and boldness.
- `index.py` embeds the chunks with FastEmbed (`BAAI/bge-small-en-v1.5`) and stores them in a local Qdrant index (no Docker needed).
- `llm.py` talks to any OpenAI-compatible endpoint. The default is a local **Ollama** model (`qwen2.5:7b`), so no API key is needed. It counts tokens and seconds for every call.
- `evals/` has the 12 test questions, 6 held-out questions (`fresh.jsonl`), the runner and the results.

## Run it

```
cd paperscout
pip install -r requirements.txt
ollama pull qwen2.5:7b                      # or set LLM_BASE_URL / LLM_API_KEY / LLM_MODEL in .env
python -m paperscout.fetch_papers           # 24 PDFs, about 2 minutes
python -m paperscout.parse --parser pymupdf # or --parser docling (slower, better tables and headings)
python -m paperscout.index

python -m paperscout.baseline "What are the layers of H-MEM's hierarchical memory?"
python -m paperscout.solution_a_corrective "How do MEXTRA and ADAM extract data from agent memory?"
python -m paperscout.solution_b_agent "How do EvoMemBench and Evo-Memory differ in the way they evaluate agent memory?"
python -m paperscout.solution_c_router_agent "In the Generative Agents paper, which scores are combined to retrieve memories?"

python evals/run.py                         # all 12 questions through all four approaches
python evals/run.py --set fresh baseline solution_c   # 6 held-out questions
```

Set `PARSER=docling` in `.env` to use the Docling chunks and index instead.

## Results

24 papers, 12 questions (4 single-fact, 4 comparisons, 4 about papers that are not indexed), local
Qwen2.5-7B on a laptop GPU. Correctness is scored by hand against short expected answers
([`evals/scores.csv`](evals/scores.csv), a first pass that the team still has to review).

| Approach | Correct | Partly | Honest "not found" | Wrong | Right paper reached | Avg tokens | Avg seconds |
|---|---|---|---|---|---|---|---|
| Baseline: plain RAG | 5 | 5 | 2 | 0 | 7/12 | 2,443 | 5.4 |
| Solution A: corrective workflow | 6 | 3 | 3 | 0 | 9/12 | 3,022 | 6.4 |
| Solution B: tool-calling agent | 3 | 5 | 2 | 2 | 7/12 | 2,494 | 7.3 |
| **Solution C: router + guarded agent** | **10** | 2 | 0 | **0** | **12/12** | 6,083 | 18.8 |

Solution C's cost sits where it should. Single-fact questions cost the same as plain RAG (about 2,300 tokens,
5 seconds). Comparisons cost about 3,600 tokens and 12 seconds. Questions about a missing paper cost about 12,000
tokens and 40 seconds, because the agent downloads and indexes the paper before reading it.

**Held-out check.** The router was written while looking at the 12 questions, so we wrote 6 new ones afterwards
(`evals/fresh.jsonl`) and ran them once, untouched:

| Approach | Right paper reached | Says "not found" | Avg tokens | Avg seconds |
|---|---|---|---|---|
| Baseline | 3/6 | 3 | 1,935 | 3.0 |
| Solution C | **6/6** | 0 | 4,521 | 13.3 |

Solution C answered both held-out questions about missing papers (Reflexion, MemoryBank) from the original
papers, and read both sides of both comparisons.

What the first run of the baseline, A and B showed, and what Solution C changed:

- **Plain RAG is hard to beat on single-fact questions.** The extra calls buy nothing there.
- **Comparisons are answered secondhand.** Every approach described Evo-Memory only through what the EvoMemBench
  paper says about it, without reading Evo-Memory.
- **Solution A is the most honest.** It made nothing up, refused when the papers did not cover a question, and
  pointed to the right paper on arXiv for MemGPT.
- **Solution B did not behave like an agent yet.** On all 12 questions it made a single `search_index` call. It
  never used `read_section` or `search_arxiv`, and it got two facts wrong. With a 7B local model, letting the model
  choose is not enough: it needs rules on when it may stop.
- **Solution C adds those rules.** The guard stopped an early answer on 3 of the 4 missing-paper questions. Once,
  the agent ignored the guard twice, and the code fetched the paper itself. Hybrid search also fixed a single-fact
  miss: "15 memory methods" sits in a passage that dense search alone did not rank highly.

Per-question answers are in `evals/results/` (Solution C's include its route and full trace), and Solution B's
step-by-step traces are in `evals/traces/`.

## What a better version would change

See [`docs/next.md`](docs/next.md).
