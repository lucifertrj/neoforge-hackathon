# CiteScout

A research paper assistant that decides where to look.

Ask "How do Self-RAG and CRAG differ in how they judge retrieved passages?" and one search over text chunks rarely covers both papers. Ask about a paper that isn't in the library and plain RAG has nothing to work with. Ask which papers cite both and no chunk holds the answer. CiteScout routes each question to the cheapest method that can answer it, then checks the answer in code before showing it.

Built for **Case study 3, "Research paper assistant that decides where to look"** ([brief](docs/case-study/)). The library is 30 arXiv papers on RAG and LLM agents.

## Team

Aarnav Manuvinakurake, Nischith T P, Pramod T Satish, Purushotham M S, Rahul R Nair

## The five systems

All five answer the same questions with the same model and the same library.

| System | How it works | New compared with the one before |
|---|---|---|
| **Baseline** | One dense search, one cited answer | The score to beat |
| **A: corrective workflow** | Search, grade, rewrite once, fall back to arXiv, answer, self-check | Fixed steps that recover from a weak search |
| **B: tool-calling agent** | The model chooses between `search_index`, `read_section` and `search_arxiv`, at most 5 calls | The model decides the steps |
| **C: router + guardrails** | Rules pick a lane, missing papers are downloaded and indexed on the spot, hybrid search, code checks every citation and number | Decisions move from the model into code |
| **D: C + citation graph** | Citation questions go to a graph built from the reference lists | Exact multi-paper answers with no model call |

```mermaid
flowchart LR
  Q[Question] --> G{Citation question?}
  G -- yes --> KG[Citation graph, pure code]
  G -- no --> R{Papers named?}
  R -- one --> S[Search inside it]
  R -- several --> M[Search inside each]
  R -- not in library --> F[Fetch from arXiv, index, search]
  R -- none --> O[Search everything]
  S & M & F & O --> W[Model writes a cited answer]
  W --> V{Citations and numbers check out?}
  V -- yes --> A[Answer]
  V -- no, once --> W
  V -- no, twice --> N[NOT_FOUND]
```

A sixth variant, **C without its checks** (`c0`), runs only in the evaluation. It shows what the checks are worth.

## Optimised search

`evals/tune.py` picks the search settings by a staged grid search over 45 settings: BM25's `k1` and `b`, the weight of dense search, the fusion constant and the number of results fused. The objective is MRR@10. Sentences from the abstracts are the queries, and the abstracts are hidden from the search. Half of the papers choose the settings and the other half judge them. The app then uses the chosen values from `data/tuned.json`.

## Results

<!-- results:start -->
**Search tuning**, judged on 99 queries from 15 papers that were not used for tuning:

| Search | MRR@10 | 95% interval | Right paper first |
|---|---|---|---|
| Dense | 0.779 | 0.683-0.869 | 71.7% |
| BM25 | 0.920 | 0.862-0.974 | 87.9% |
| Hybrid, default settings | 0.883 | 0.823-0.938 | 83.8% |
| Hybrid, tuned | 0.918 | 0.856-0.973 | 87.9% |

Tuned hybrid search clearly beats dense search (McNemar p < 0.001). It is level with BM25, and its lead over the default settings could be chance (p = 0.39).

**Citation graph:** the rules recognise 13 of 14 citation questions. The graph gives the same papers as Semantic Scholar for 7 of those 13 (mean F1 0.64). In the other 6 the reference lists in the papers support the graph. Run `python -m evals.graph_check` to see each difference.

**Comparison of the five systems: pending.** The full run has not been done yet.
<!-- results:end -->

## Run it

You need Python 3.10 or newer and [Ollama](https://ollama.com). No API key and no Docker.

**Quick start:** run `start.cmd` on Windows, or `sh start.sh` on Mac and Linux. The first run installs the packages, downloads the model (4.7 GB) and the 30 papers, builds the index and opens the demo page. Later runs go straight to the demo.

**Or step by step:**

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
ollama pull qwen2.5:7b
```

If 7B is too big for your machine, pull `qwen2.5:3b` and set `LLM_MODEL=qwen2.5:3b` in `.env`. To use a cloud model, see the examples in `.env.example`.

```bash
python -m cite_scout ingest       # downloads and indexes 30 papers
python -m cite_scout check        # is the model reachable?
python -m cite_scout ask "How do MemGPT and Generative Agents each manage memory?"
python -m cite_scout ask "Which papers cite both Self-RAG and FLARE?" --trace
streamlit run app.py               # compare systems side by side
```

Use one of these at a time, because the embedded index allows one process.

## Evaluate it

```bash
python -m evals.check_gold         # is the answer key right? fix any problem first
python -m evals.build_graph_gold   # citation answer key from Semantic Scholar
python -m evals.graph_check        # citation graph against that key, no model needed
python -m evals.tune               # choose the search settings, no model needed
python -m evals.retrieval          # dense vs BM25 vs hybrid on the real questions
python -m evals.run --run first --limit 2      # quick trial, shows time per question
python -m evals.run --run quick --quick        # small balanced sample
python -m evals.run --run first    # all 64 questions on 5 systems and c0, continues if stopped
python -m evals.report --run first # fills in the tables above
```

| Test set | Questions | Purpose |
|---|---|---|
| `main` | 35 | 10 single-fact, 10 comparisons, 10 that need a new paper, 5 with no answer |
| `heldout` | 15 | Different questions and wording, not used to set the routing rules |
| `graph` | 14 | Citation questions, to test whether the graph lane earns its place |

Tune before the full run. A run refuses to continue after its settings change.

Every answer is saved with its trace, tokens and seconds in `evals/results/<run>/`. To score by hand, as the case study asks, put 0, 1 or 2 in the `human_score` column of `scores.csv` and run the report again.

How scoring stays honest:

- **Facts found** checks that required facts are in the answer. It is a proxy, so score by hand too.
- **Crashes and network errors count as wrong.** An arXiv outage never passes for a correct refusal.
- **The citation answer key comes from Semantic Scholar**, not from our own graph.
- **A paper fetched for one question is gone by the next.** No system benefits from another's download.
- **One system runs at a time.** Asking two systems the same question back to back lets the model server reuse the prompt, which makes the second one look faster.
- **Time waiting on arXiv is measured separately**, since cached requests would favour whichever system runs last.

## Known limits

- C's design comes from expected weaknesses of the Baseline, A and B, not measured ones, because no evaluation had been run when it was written. Read the first run's failures and revise it.
- The held-out questions were written by the same author as the router. A teammate should add some without seeing the rules.
- Two test questions are already known to get past the rules: `g14` never says "cite", and `h15` names an invented paper in a form the name pattern misses. They stay in as real failures.
- The checks accept a wrong claim with a real citation. In a first test, C credited CRAG with a critic model that the CRAG paper attributes to Self-RAG.
- The number check catches invented figures, not a real figure used for the wrong claim. It can also reject correct arithmetic.
- The graph sees only the 30 library papers, and it misses a citation when the reference list is parsed badly.
- PyMuPDF flattens tables. For better tables, run `pip install -r requirements-docling.txt`, delete `data/parsed/` and ingest again.

## Code map

```
cite_scout/   config, arXiv client, parsing, chunking, index, graph, guardrails
  systems/     baseline, corrective (A), agent (B), guarded (C), graph_lane (D)
evals/         questions, runner, report, answer-key checks
tests/         offline tests with made-up PDFs and a scripted model
data/          corpus.json lists the 30 papers, the rest is rebuilt by ingest
```

Run the tests with `python -m pytest`. They check the plumbing, not answer quality.

Next steps are in [docs/next.md](docs/next.md).
