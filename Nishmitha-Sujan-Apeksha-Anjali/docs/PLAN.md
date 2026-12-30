# RPA — build plan (final draft, revision 6)

**Goal:** a research-paper assistant that decides where to look — local index, a specific
section, or arXiv — and answers with references a reader can check, plus the evidence to say
when that extra work is worth paying for.

**Architecture:** arXiv PDFs → Docling → section tree → chunks → Qdrant. Two answerers share one
retriever, one model, one answer contract: *plain RAG* (one retrieval, one call) and an *agent*
(LangGraph loop, three tools, hard cap of 5 tool calls). A deterministic verifier checks every
quoted citation against the source text before anything is returned. A router picks between them.

**Stack:** Python 3.12, Docling, Qdrant, LangGraph, Anthropic SDK (`claude-opus-5-6`, configurable),
fastembed, FastAPI, Typer.

**Topic:** memory for LLM agents. 25 papers indexed, 10 deliberately held out.

---

## 1. What "businesses can rely on it" means here

Each promise is enforced by code and has a test. Anything not on this list is not promised.

| # | Promise | Enforced by |
|---|---|---|
| P1 | No answer is labelled `answered` without at least one citation whose quote was found verbatim in the cited passage | `answer.verify` |
| P2 | Never more than 5 tool calls per question, whatever the model asks for (parallel calls and the automatic rewrite included) | `agent` budget |
| P3 | At most one query rewrite per question | `agent` state |
| P4 | Every run leaves a trace, including runs that crash | `trace` context manager |
| P5 | A question cannot run past its time or dollar ceiling by more than the one step in flight | `agent` guards |
| P6 | "I could not find this" is a normal answer, not an error | answer contract |
| P7 | arXiv sees at most one request per 3 s from a process, and repeats come from cache | `arxiv` client |
| P8 | Text inside a paper cannot trigger an action: tools are read-only, and only papers surfaced in this run can be fetched | `tools` allow-list |

**Limit stated openly:** P1 proves the quote exists, not that it supports the sentence. That is what
the hand-scored evaluation measures.

## 2. Measured facts the plan rests on

Checked before planning, not assumed.

| Finding | Consequence |
|---|---|
| Docling puts every heading at level 1 | Rebuild the hierarchy from heading numbers |
| A figure label in MemGPT §2.2 is detected as a heading | Unnumbered headings in a numbered paper become children of the current section, so reading §2.2 still returns all of it |
| Parsing costs ~3 s/page on CPU | On-demand reading of a new paper takes about a minute: cap pages, cache on disk, tell the user |
| The arXiv API answered `Rate exceeded` to a single request from a shared cloud IP | Back off, cache, and degrade to "arXiv unavailable" instead of failing the question |
| arXiv's bulk bucket on Google Cloud Storage serves the PDFs | Use it first for PDFs; arXiv itself only for what the bucket lacks |
| Figure text leaks into MemGPT Table 1 | The by-eye check needs a tool: `rpa inspect` puts page image and parsed output side by side |
| The Claude API cannot be called from the cloud build session | Live evaluation runs on a laptop or in GitHub Actions; the build is tested with a scripted model and must say so |

## 3. How this plan was revised

Each round took one hostile viewpoint, and could only change the plan by naming a concrete failure.

**Draft 1 → 2, "why should I believe the answer?"** Draft 1 asked the model to cite passage IDs. A model
can cite a real ID for a claim it does not contain. → Citations carry a verbatim quote, checked in code; one
repair attempt; otherwise the answer is downgraded.

**Draft 2 → 3, "your evaluation is rigged."** Seven problems, all accepted:
1. *Weak baseline.* → Same retriever, k, model, effort, answer contract, and repair step for both.
2. *Baseline cannot answer new-paper questions by construction.* → Report correct abstention separately from wrong.
3. *The model may already know these famous papers.* → Third arm, `closed_book`, with no retrieval.
4. *Scorer knows which system wrote what.* → Blind scoring: shuffled, unlabelled.
5. *Tuning on the test.* → Retrieval choices use a separate dev set; the 30 questions are frozen first.
6. *n = 10 per type is small.* → Report counts and intervals, never a bare percentage.
7. *Gold answers can be wrong.* → Each carries a supporting quote, and a test checks it against the paper.

**Draft 3 → 4, "it is 3 a.m. and it is broken."** → Deadline and cost ceiling per question; trace written in
`finally`; embedded Qdrant locks to one process, so the server deployment uses real Qdrant; index name carries a
fingerprint of model + chunker so a mismatched index is refused instead of returning nonsense.

**Draft 4 → 5, "I control the PDF."** → Papers are untrusted: passages are delimited, the prompt says so, tools
are read-only, fetches are allow-listed, PDFs are capped in size and pages, and the server will not listen beyond
localhost without API keys.

**Draft 5 → 6, "delete half of it."** Cut: LangChain model wrappers (the SDK is enough inside LangGraph nodes),
an LLM judge (the brief says hand-scored), multi-agent anything, a JS framework, persistent chat history, automatic
growth of the index from searches (it would silently change the corpus under the evaluation). Reranking stays only
if the dev set shows a gain worth its latency.

## 4. Decisions taken by measurement

The rule is written before the number is known.

| Decision | Options | Rule |
|---|---|---|
| Retrieval | dense, BM25, hybrid (RRF), hybrid + cross-encoder rerank | Best recall@8 on the dev set; a simpler option wins when within 2 queries |
| Which question types earn the agent | — | Agent must win more blind head-to-heads than it loses on that type |
| Router | classify first; RAG-first and escalate on "not found" | Both computed from the same stored runs: cheapest within one question of the agent's score |

## 5. Contracts

```
search_index(query)               → up to 12 passages from the 25 papers
read_section(paper_id, section)   → that section and its subsections, as passages
search_arxiv(query)               → up to 5 papers with abstracts, each a citable passage
```

- **Everything the model can cite is a passage** with an ID (`E1`…), paper ID, section path, and page.
- `read_section` matches loosely ("experiments" → "5 Experiment Results"). No match returns the paper's outline,
  so the call is not wasted.
- `read_section` on an unindexed paper works only if this run's `search_arxiv` returned it or the user named it.
- **Answer:** `{status: answered | partial | not_found, answer: text with [n], citations: [{n, evidence_id, quote}]}`.
  After verification the status can only go down: no verified citation → `unsupported`.

**Loop**

```
think ─ tool calls ─► act ─► grade ─ weak, not yet rewritten, budget left ─► rewrite + search ─┐
  ▲                    └──────────────────────────► observe ◄────────────────────────────────┘
  └──────────────────────────────────────────────────┘
think ─ no tool calls ─► verify ─ bad quote, first time ─► repair ─► verify ─► done
```

Grading happens only when it can change something (a search, rewrite unused, budget left).
At budget, deadline, or cost ceiling the next `think` runs with tools switched off.
Message history is append-only, so prompt caching works and thinking blocks stay valid.

## 6. Files

| File (`src/rpa/`) | Owns |
|---|---|
| `config.py`, `models.py` | Settings; shared types |
| `arxiv.py` | API client: throttle, cache, back-off; PDF download |
| `parsing.py`, `structure.py` | PDF → Docling JSON; Docling JSON → section tree and chunks |
| `embed.py`, `index.py`, `library.py` | Vectors; Qdrant; parsed papers on disk and section lookup |
| `llm.py`, `gemini.py`, `prompts.py` | Claude and Gemini behind one interface: stop reasons, quota, usage, cost |
| `tools.py`, `answer.py`, `tables.py`, `trace.py` | The three tools; answer contract and verifier; damaged table rows; traces |
| `ops.py` | Daily spending limit, request log, removal of old traces |
| `baseline.py`, `agent.py`, `router.py`, `service.py` | The answerers and the façade over them |
| `web/`, built into `static/` | The web page |
| `pages.py` | A page of a paper as a picture, with a quote marked on it |
| `api.py`, `cli.py`, `inspection.py` | Interfaces |
| `evaluation/` | Runner, blind scoring, report |

## 7. Tasks

Each ends with passing tests and a commit.

- [x] **1. Foundations** — packaging, settings, types, arXiv client.
  *Tests:* ID forms (`arXiv:2310.08560v2`, URLs, old-style) normalise; two searches are ≥3 s apart; a repeat hits
  the cache; `429` retries then raises `ArxivUnavailable`; an HTML page saved as `.pdf` is rejected.
- [x] **2. Parsing and structure** — section tree, chunker, `rpa inspect`.
  *Tests:* `2.1` nests under `2`; a stray heading stays inside its section; appendix `A.1` nests; a table is one
  chunk with its caption; no text lost between document and chunks; every chunk has paper, section, page.
- [x] **3. Index** — dense + BM25 in Qdrant, ingestion.
  *Tests:* re-ingest leaves no duplicates; reference lists are not searchable; wrong fingerprint is refused.
- [x] **4. Corpus check** — ingest 25 papers, look at tables and two-column pages, record findings in `docs/PARSING_QA.md`.
- [x] **5. Dev set and retrieval bake-off** — apply the §4 rule, record in `docs/RETRIEVAL.md`.
- [x] **6. Answer contract, verifier, LLM wrapper, trace.**
  *Tests:* altered quote fails; quote across a line break, ligature, or table cell passes; refusal, truncation and
  schema failure each handled; crash still writes a trace.
- [x] **7. Tools and plain RAG.**
- [x] **8. Agent.** *Tests:* P2 with 7 parallel calls; P3; weak grade triggers exactly one rewrite; deadline and
  cost stop the loop; an unlisted paper is refused; arXiv down still yields an answer.
- [x] **9. Router, service, CLI, API, web page.** *Tests:* escalation on `not_found`; auth; refuses public bind without keys.
- [ ] **10. Evaluation** (built; the live run and the hand scoring are still to do) — 30 frozen questions with verified gold quotes, three arms, blind scoring, report, policy simulation.
- [x] **11. Delivery** — Dockerfile, compose, CI, evaluation workflow, README.
- [x] **12. Final audit** — run everything end to end, re-read the brief line by line, list what was not verified.

## 8. Most likely to bite, and the test that pins each

| Input | Expected |
|---|---|
| Papers with no heading numbers | Flat sections still readable by name |
| The question asks about something no paper covers | `not_found`, not a guess |
| The user names a paper by title or nickname ("the MemGPT paper") | Resolves through the catalogue in the prompt |
| Two processes open the embedded index | Clear message naming the fix, no stack trace |
| A paper withdrawn, or with no PDF | Tool reports it; the loop continues |
