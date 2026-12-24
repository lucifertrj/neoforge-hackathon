# PaperScout: a research paper assistant that decides where to look

**Case study 3 of 5 (intermediate, agentic RAG)** of the NeoForge hackathon.

> A student asks, "How do these two papers differ in the way they evaluate agent memory?" One search over text
> chunks rarely answers this. Build an agent that chooses between searching a local index, reading a specific
> section and looking for new papers, then answers with references.
>
> (the case study's problem statement)

PaperScout answers questions about 24 arXiv papers on **memory in LLM agents** (or a collection you build on any
other topic), with a reference to the paper and section behind every claim. We built the case study's baseline and agent, then two more versions that fix what the
measurements showed, and we compare all of them on the same questions.

## Quick start: one click

You need **Python 3.10 or newer**. Then:

- **Windows:** double-click `start.cmd`
- **Mac or Linux:** run `./start.sh`

The first run sets everything up and takes about 5 to 10 minutes: a Python environment, the packages, the 24
papers we evaluated on (from arXiv), the search index and the knowledge graph. Later runs start in seconds. Then
the demo opens in your browser at http://127.0.0.1:8000.

**The LLM:** if [Ollama](https://ollama.com/download) is installed, the setup downloads `qwen2.5:7b` (free, runs
locally, about 4.7 GB once). Without Ollama, pick OpenRouter, OpenAI or Groq in the **Model** box on the Ask page
(or the Settings tab) and paste your API key. Any other OpenAI-compatible service works from Settings. The key is
saved only in `paperscout/.env` on your computer.

**The website:**

| Tab | What you can do |
|---|---|
| Ask | Pick versions in the side panel and ask your own question or an evaluation question. The answers come as a chat, one column per version side by side, each with the path it took, references, tokens, seconds and every step. Each version's pipeline is drawn with arrows, and the path the last answer took lights up. The Model box picks a local Ollama model or a cloud model with your key. |
| Papers | Shows the collection in use. The **default collection** is the 24 papers on memory in LLM agents that every result here was measured on. Add papers to it from an arXiv search, or **start a new collection on another topic**: type a topic and a number of papers, and it fetches, parses, indexes and graphs them (about 3 minutes for 6 to 15 papers). Every version then answers from it, and the agents are told its topic. Switch back to the default any time. |
| Knowledge graph | The actual graph, drawn: papers and the benchmarks, methods and datasets they mention, linked. Drag, zoom, hover to see a node's links, click for the evidence sentences. Misspell a name in the lookup to see the "did you mean" feedback Solution D's agent gets. |
| Results | The evaluation tables, and every question's answers from every version, with hand scores. |
| Settings | The same choice of model with every option: any OpenAI-compatible base URL, model name and key, tested on save. |

## Team

**Team name:** `<TEAM NAME>`

| Name | USN |
|---|---|
| K. H. Akash | 1BM24AD003 |
| Rachith M | 1BM24AD048 |
| Marthala Yaswanth Reddy | 1BM22AD035 |
| Dashrath H. S. | 1BM24AD016 |
| D Kushal Raju | 1BM24AD015 |

## The five versions

| Version | File | In one line |
|---|---|---|
| **Baseline: plain RAG** | `paperscout/baseline.py` | One retrieval (top 5 passages), one answer with references. Step 2 of the case study. |
| **A: corrective workflow** | `paperscout/solution_a_corrective.py` | Code fixes every step: retrieve, the LLM grades the passages, rewrite the query once if they are weak, answer, search arXiv if the papers do not cover it. Step 4. |
| **B: tool-calling agent** | `paperscout/solution_b_agent.py` | The LLM picks each step from the three tools of step 3: `search_index`, `read_section`, `search_arxiv`. At most 5 calls, every step traced. Steps 3 and 5. |
| **C: router + guarded agent** | `paperscout/solution_c_router_agent.py` | The stretch goal. Easy questions go to plain RAG, hard ones to an agent. Rules in code make the agent read every paper it is asked about, and fetch a missing paper instead of guessing. |
| **D: C + agentic graph RAG** | `paperscout/graph.py`, `paperscout/solution_d_graph_agent.py` | Adds a knowledge graph of the collection for "which papers ..." questions that span many papers. Everything else goes to C. |

Why there are five: B, the plain agent, did worse than the baseline (see the results). C and D are what we built
to fix the problems the measurements showed, each tested on questions it was not tuned on.

## Human thought

*Written by Dashrath H. S., not by AI. Everyone writes their documentation with AI now, so this section is my way
of showing the evaluators that I have understood this project. It is what I said, lightly edited.*

The idea of this project is a research assistant for someone doing prior-art research, or researching the domain
they are writing a paper in. You cannot feed an LLM everything, so it has to be given only what matters.

Our baseline is a pure RAG pipeline. The other solutions turn it into a loop. The last one is graph RAG: the
knowledge is mapped out as a graph, and retrieval happens from there. That gives it more structure than cosine
similarity alone. For now, our graph links papers through the names they mention (benchmarks, methods, datasets);
with a knowledge structure like that behind it, it fetches the most important and most relevant information,
which is what the LLM actually needs to process. That is the idea we have.

## Data

- **24 arXiv papers** on memory in LLM agents (the case study asks for 20 to 30 on one topic), found with the
  arXiv API query in `paperscout/fetch_papers.py`.
- **The arXiv API** for finding more papers while answering. Following its terms of use, every request waits
  3 seconds.

## Stack

| Case study suggests | We used | Why |
|---|---|---|
| Docling for PDF parsing | **Docling**, plus a fast PyMuPDF fallback | Docling took 21 minutes for 24 papers on a laptop CPU. The baseline reached the right paper on 8/12 questions with Docling and 7/12 with the fallback (`evals/results/baseline-docling.json`), close enough that the reported runs use the fallback, which takes 12 seconds. `--parser docling` switches. |
| Qdrant | **Qdrant** in local mode, FastEmbed `BAAI/bge-small-en-v1.5` | No Docker needed. BM25 is added for hybrid search in C and D. |
| LangGraph for the agent loop | A plain Python loop | Each loop is about 100 lines and its rules (guards, the 5-call cap) are easy to read in one place. LangGraph is on the list in `docs/next.md`. |
| One LLM with tool calling | **Qwen2.5-7B** through Ollama, locally | No API key and no cost. Any OpenAI-compatible endpoint works (`.env.example`). |

## Build steps (from the case study) and where each is

| Step | Where | Done |
|---|---|---|
| 1. Parse the PDFs with Docling, check tables and two-column pages by eye. Store paper ID and section name with each chunk. | `paperscout/parse.py` (`--parser docling`). Chunks of about 300 words carry paper ID, title and section. Reference lists are left out. | Yes. Parsed Markdown is in `data/parsed/` for checking by eye. |
| 2. Plain RAG first: one retrieval, one answer. Keep it as the baseline. | `paperscout/baseline.py` | Yes |
| 3. Three tools: `search_index(query)`, `read_section(paper_id, section)`, `search_arxiv(query)`. | `paperscout/tools.py` | Yes, used by B. C and D add `find_paper`, `find_on_arxiv`, `add_paper` and the graph tools. |
| 4. The agent grades what it retrieved and rewrites the query once if the results are weak. | Solution A (`solution_a_corrective.py`) | Yes |
| 5. Cap the loop at 5 tool calls and save a trace of every step. | B, C, D: `MAX_TOOL_CALLS = 5` | Yes. B's traces are in `evals/traces/`; C's and D's are in each answer's `trace` in `evals/results/`. |
| Stretch: route easy questions to plain RAG and hard ones to the agent, then measure what that saves. | Solution C (and D's extra route) | Yes, see "What routing saves". |

## Run it step by step (without the website)

```
cd paperscout
pip install -r requirements.txt             # add requirements-docling.txt for the Docling parser (about 2 GB)
ollama pull qwen2.5:7b                      # or set LLM_BASE_URL / LLM_API_KEY / LLM_MODEL in .env
python -m paperscout.fetch_papers           # the 24 papers in data/papers.json, about 2 minutes
python -m paperscout.parse --parser pymupdf # or --parser docling (slower, better tables and headings)
python -m paperscout.index
python -m paperscout.graph --build          # the knowledge graph for Solution D (no LLM calls, about 3 seconds)

python -m paperscout.baseline "What are the layers of H-MEM's hierarchical memory?"
python -m paperscout.solution_a_corrective "How do MEXTRA and ADAM extract data from agent memory?"
python -m paperscout.solution_b_agent "How do EvoMemBench and Evo-Memory differ in the way they evaluate agent memory?"
python -m paperscout.solution_c_router_agent "In the Generative Agents paper, which scores are combined to retrieve memories?"
python -m paperscout.solution_d_graph_agent "Which papers in the collection evaluate on the LoCoMo benchmark?"
python -m paperscout.app                    # the website

python -m paperscout.library "protein structure prediction" --papers 15   # a new collection on another topic
PAPERSCOUT_DATA=data/collections/protein-structure-prediction python -m paperscout.solution_d_graph_agent "Which papers use AlphaFold?"

python evals/run.py                                    # the 12 questions, all five versions (about 30 minutes locally)
python evals/run.py --set fresh baseline solution_c solution_d   # 6 held-out questions
python evals/run.py --set graph baseline solution_c solution_d   # 6 "which papers ..." questions
```

## How we know it works

The case study asks for three measurements.

### 1. Answer correctness

Every answer is scored by hand against a short expected answer in [`evals/scores.csv`](evals/scores.csv)
(correct, partly, honest "not found", wrong). C's hand scores are from its run before the 5-call cap; its later
run reached the same 12/12 papers. "Right paper reached" means the answer cites the paper that holds the
answer.

**12 questions: 4 single-fact, 4 comparisons, 4 that need a new paper** (`evals/questions.jsonl`)

| Version | Correct | Partly | Honest "not found" | Wrong | Right paper reached | Avg tokens | Avg seconds |
|---|---|---|---|---|---|---|---|
| Baseline | 5 | 5 | 2 | 0 | 7/12 | 2,443 | 5.4 |
| A: corrective workflow | 6 | 3 | 3 | 0 | 9/12 | 3,022 | 6.4 |
| B: tool-calling agent | 3 | 5 | 2 | 2 | 7/12 | 2,494 | 7.3 |
| **C: router + guarded agent** | **10** | 2 | 0 | **0** | **12/12** | 5,848 | 18.9 |
| D: C + graph | none of these is a "which papers" question, so D sends all 12 to C | | | | 12/12 | 5,848 | 21.0 |

**6 held-out questions** (`evals/fresh.jsonl`, 2 of each type), written after C's router was finished and run
once, untouched:

| Version | Right paper reached | Says "not found" | Avg tokens | Avg seconds |
|---|---|---|---|---|
| Baseline | 3/6 | 3 | 1,935 | 3.0 |
| C | **6/6** | 0 | 4,526 | 17.3 |
| D | **6/6** | 0 | 4,526 | 16.6 |

**6 many-paper questions** (`evals/graph.jsonl`), the kind a literature review asks: "which papers evaluate on
LoCoMo?", "which papers discuss both LoCoMo and LongMemEval?". The answer is a set of 4 to 11 papers. The expected
set comes from a plain text search of every chunk, not from the graph. This tests "which papers mention X", which
suits a graph of names; ideas phrased differently in each paper are not tested.

| Version | Share of expected papers cited | Avg tokens | Avg seconds |
|---|---|---|---|
| Baseline | 15% | 2,397 | 3.7 |
| C | 0% | 9,210 | 49.5 |
| **D** | **90%** (4 of 6 complete, no wrong papers) | 4,226 | 19.8 |

**Not done yet:** the case study asks for **30** questions (10 of each type). We have 18 of the three types
(12 + 6 held-out) plus the 6 many-paper ones. Growing the set to 10/10/10 is the first item in `docs/next.md`.

### 2. Tool choice (read from the traces)

- **B chose badly.** On all 12 questions it made one `search_index` call and answered. It never used
  `read_section` or `search_arxiv`, and it got two facts wrong. Letting a 7B model choose freely was not enough.
- **C's rules fixed that.** On comparisons it searched inside each named paper. On 3 of the 4 missing-paper
  questions it tried to answer early and the guard sent it back; once it ignored the guard twice and the code
  fetched the paper itself. Every missing paper was found on arXiv, downloaded, indexed and read.
- **The 5-call cap costs D a little.** On "which papers" questions D found 96% of the papers when it could use 8
  calls, and 90% with 5: on two questions it listed only part of the set.
- **C still chose badly on "which papers" questions.** It read "LoCoMo" as a missing paper and downloaded the
  LoCoMo paper, when the question was about our papers. D's graph route fixes this.
- **D's graph agent on its own also chose badly elsewhere.** On the 12 questions it scored 9/12 at about twice
  C's tokens (`evals/results/solution_d_graph_only.json`): asked about one paper, it read what other papers say
  about it. So D sends only "which papers" questions to the graph.

### 3. Cost and latency (agent vs plain RAG)

| | Avg tokens | Avg seconds |
|---|---|---|
| Plain RAG on everything (baseline) | 2,443 | 5.4 |
| Agent on everything (B) | 2,494 | 7.3 |
| C, single-fact questions (sent to plain RAG) | 2,298 | 4.6 |
| C, comparisons (agent) | 3,604 | 11.7 |
| C, questions that need a new paper (agent downloads and reads it) | 11,644 | 40.5 |
| D, many-paper questions (graph agent) | 4,226 | 19.8 |

B costs about the same as plain RAG only because it barely acted.

## Which question types justify the extra calls

The case study warns: "Assuming the agent is better because it does more." Our answer:

| Question type | Best version | Worth the extra calls? |
|---|---|---|
| Single fact in one indexed paper | Plain RAG (inside C) | **No.** Plain RAG was as good, and the agent added nothing. |
| Comparison of two indexed papers | C's agent | **Yes, modestly.** About 1.5 times the tokens, but it reads both papers instead of one paper's description of the other. |
| Needs a paper that is not indexed | C's agent | **Yes, clearly.** Plain RAG can only say "not found". The agent finds, downloads and reads the paper, at about 5 times the tokens. |
| "Which papers ..." across the collection | D's graph agent | **Yes, clearly.** Plain RAG sees 5 passages and cannot list 11 papers. |

## What routing saves (the stretch goal)

We ran the 4 single-fact questions both ways (`evals/results/routing_check.json`):

| Single-fact questions | Right paper | Avg tokens | Avg seconds |
|---|---|---|---|
| Sent to C's agent | 3/4 (said "14 methods" where the paper says 15) | 2,540 | 8.5 |
| **Routed to plain RAG, as C does** | **4/4** | **2,298** | **4.6** |

Routing saves about 10% of the tokens and 46% of the time on single-fact questions, and the answers are better.
D's graph route saves more on "which papers" questions: 4,226 tokens instead of C's 9,210, and it finds 90% of the
papers where C finds none.

## Limits

- 24 papers and 24 questions of the four types is small, and the questions were written by us.
- Hand scoring is a first pass by the team, not a blind review.
- The graph knows things by name only (benchmarks, methods, datasets, models), not ideas phrased differently.
- One local 7B model. A stronger model may need fewer guards.
- A collection built on another topic in the demo works with every version, but has no evaluation questions.

## What a better version would change

See [`docs/next.md`](docs/next.md).
