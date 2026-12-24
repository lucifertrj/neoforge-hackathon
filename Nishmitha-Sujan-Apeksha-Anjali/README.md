# RPA: a research paper assistant that decides where to look

**Team:** Nishmitha Vijay, B Sujan Kumar, Apeksha Sanjay Hudali and Anjali

**Source:** https://github.com/BSujanK/RPA

Ask a question about a set of papers. RPA searches its own index, opens a specific section, or looks for new papers on
arXiv, and answers with references. Every reference carries words copied from the paper, and code checks that those
words are really there before you see the answer.

The included collection is 25 arXiv papers on memory for LLM agents.

## Results so far

On 24 December 2026 all 30 test questions ran on Gemini 3.5 Flash-Lite, through plain RAG and through the agent. The
figures are medians for one question; cost is the list price.

| Question type | System | Gave an answer | Seconds | Tokens | Cost |
| --- | --- | --- | --- | --- | --- |
| Single fact | Plain RAG | 10/10 | 2.2 | 4,171 | $0.0026 |
| | Agent | 10/10 | 7.6 | 15,392 | $0.0057 |
| Comparison | Plain RAG | 10/10 | 6.7 | 5,361 | $0.0055 |
| | Agent | 10/10, one partial | 10.4 | 32,730 | $0.0134 |
| Needs a new paper | Plain RAG | 0/10 | 2.0 | 4,062 | $0.0022 |
| | Agent | 8/10 | 52.6 | 37,713 | $0.0118 |

**Giving an answer is not the same as being right.** The answers are being scored by hand, without showing which system
wrote them. Until that is done, this does not say which questions justify the agent's extra calls. Plain RAG cannot
reach papers outside its index, so its 0/10 there is expected.

Also measured: [how well search finds things](docs/RETRIEVAL.md) and [how well PDFs are read](docs/PARSING_QA.md).

## Start

You need Python 3.12 or 3.13, [uv](https://docs.astral.sh/uv/), about 5 GB of disk, and a [Gemini API key](https://aistudio.google.com/apikey). A Claude
key works too.

```bash
uv sync
cp .env.example .env   # then put your key after GEMINI_API_KEY=
uv run rpa ingest
uv run rpa ask "How do LongMemEval and LoCoMo differ in the way they evaluate agent memory?"
```

`ingest` downloads and parses the papers once, at roughly 3 seconds a page. With 16 GB of memory, `--workers 3` is
faster. After that:

| Command | What it does |
| --- | --- |
| `rpa ask "..." --mode rag` | Answer with plain RAG. Also `agent`, or `auto` (the default), which picks. |
| `rpa trace last` | Every step of the last run, with tokens and cost |
| `rpa serve` | Web page and API at http://127.0.0.1:8000 |
| `rpa inspect 2310.08560` | Each PDF page beside the text taken from it |

To use other papers, edit `corpus/papers.yaml` and run `rpa ingest` again. Every setting in
[`config.py`](src/rpa/config.py) can be changed with an `RPA_` variable or in `.env`.

## How it answers

**Plain RAG:** one search, one answer.

**The agent** chooses its own steps, built with LangGraph:

| Tool | Use |
| --- | --- |
| `search_index(query)` | Find passages in the 25 papers |
| `read_section(paper_id, section)` | Read a whole section of a paper |
| `search_arxiv(query)` | Find papers that are not in the index. It can then open one, which takes about a minute the first time. |

It grades what a search returned and rewrites the query once if the result is weak. It stops after 5 tool calls, 240
seconds, or $0.75, then answers from what it has.

**The router** (`auto`) sends easy questions to plain RAG and the rest to the agent. If plain RAG cannot answer, the
agent takes over from what was already found.

### What the status means

| Status | Meaning |
| --- | --- |
| `answered` | Every quote was found word for word in the passage it cites |
| `partial` | Something is missing or could not be supported. Bad quotes are marked. |
| `not_found` | The papers do not cover it |
| `unsupported` | No quote could be verified. Do not rely on it. |

### The web page

The map on the right has one cell for each page of each paper. While a question is being answered, a route is drawn
through the pages that were read, and the pages that were quoted turn yellow. Choose a quote to see the real page with
the words marked on it, or any cell to read that page. Type `@` to pick a paper by name.

## What to be careful about

- A verified quote proves that the words are in the paper. It does not prove that the sentence citing them is right.
- Numbers from tables need checking against the PDF. Rows that were parsed together or lost their label are
  detected and flagged, but a wrong label is not. [Details](docs/PARSING_QA.md).
- arXiv sometimes refuses searches from shared cloud addresses. RPA waits and retries, then says that new papers could
  not be checked.
- Traces in `runs/` hold questions and passages from papers. The Docker setup deletes them after 30 days; otherwise they
  are kept until you set `RPA_TRACE_DAYS`.
- API keys are shared secrets. The spending limit covers the whole server, not each key.
- Run one copy of the server. The arXiv request limit and the daily spending limit are kept inside one process.

## Evaluation

[`evals/questions.yaml`](evals/questions.yaml) holds 10 single-fact questions, 10 comparisons, and 10 that need a paper
outside the index. Each has a gold answer and quotes that are checked against the papers.

```bash
uv run rpa eval run eval_runs/first
uv run rpa eval score eval_runs/first
uv run rpa eval traces eval_runs/first
uv run rpa eval report eval_runs/first
```

1. **run** answers all 30 with plain RAG, with the agent, and with no papers at all, which shows what the model already
   knew. It asks before spending: at most about $45 with the default limits. If it stops, run it again to continue.
2. **score** shows each answer beside the gold one, without saying which system wrote it. You give 0, 1 or 2.
3. **traces** shows the agent's steps, and you say whether its choice of tools was sensible.
4. **report** gives quality, tokens, seconds and cost for each question type, says which types justify the agent, and
   works out what routing would have saved.

The rule was fixed in advance: the agent is worth it for a question type if it wins more questions than it loses there.
Ten questions a type is few, so the report shows intervals. The questions were written by Claude while building this;
check the gold answers as you score.

The order of the two systems is mixed from question to question, so neither always gets the colder start.

## Running it as a service

```bash
cp .env.example .env   # then fill in GEMINI_API_KEY and RPA_API_KEYS
docker compose run --rm app ingest
docker compose up -d
```

This runs a Qdrant server and the app, which listens on this machine only. Put a TLS proxy in front before opening it
to others. The app stops taking questions once it has spent $20 in a day (`RPA_DAILY_BUDGET_USD`). It logs one JSON line
per question with the status, time, tokens and cost, but never the question itself.

```bash
curl http://127.0.0.1:8000/v1/ask -H "Authorization: Bearer $RPA_API_KEYS" -H "Content-Type: application/json" \
  -d '{"question": "What is MemGPT?", "mode": "auto"}'
```

`/v1/ask/stream` sends each step as it happens, `/v1/runs/{id}` returns a trace, `/healthz` and `/readyz` are for
monitoring, and `/docs` describes the rest.

**About the model.** The name in `RPA_MODEL` decides which API is used. The default, `gemini-helium`, needs
`GEMINI_API_KEY` and has a free tier. Free keys allow few requests a minute and a day: RPA waits when the minute is
full, keeps that wait out of the reported seconds, and stops with a message when the day is used up. Google may use what
you send on the free tier to improve its products. For Claude, set `RPA_MODEL=claude-opus-5-6` and `ANTHROPIC_API_KEY`.
That model needs 30-day data retention; without it, use `claude-opus-5-5`. If a safety filter declines a request to
Claude, Anthropic retries it on another Claude model. The dollar figures are list prices, also when a free key was used.

## Development

```bash
uv run pytest && uv run ruff check && uv run ruff format --check && uv run mypy
```

The web page is in `web/` (React, TypeScript, Vite). Its built files are kept in `src/rpa/static`, so running RPA does
not need Node. After changing it, build it and commit both. `npm run dev` works against a running `rpa serve`.

```bash
cd web && npm ci && npm test && npm run build
```

The tests need no network, API key, or papers. [`docs/PLAN.md`](docs/PLAN.md) records the design and why it was chosen.

## Data and terms

RPA keeps to the [arXiv API terms](https://info.arxiv.org/help/api/tou.html): one connection, at least 3 seconds
between requests, and cached results. Papers belong to their authors, so PDFs and their text stay in `data/`, which is
never committed.

Thank you to arXiv for use of its open access interoperability.
