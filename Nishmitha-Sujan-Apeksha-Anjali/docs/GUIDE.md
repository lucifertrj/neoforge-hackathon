# CiteFold operator guide

[Back to CiteFold](../README.md)

Run commands from the repository root. The Python package and command-line tool use the name `rpa`. These instructions cover the full Python server.

## Results so far

The [recorded Gemini evaluation](https://github.com/BSujanK/CiteFold/tree/main/evals/results/2026-12-24-gemini-3.5-flash-lite/) contains 90 answers.
Each of the 30 questions has an agent, plain RAG and closed-book response. The repository does not include
blind scores for these answers, so the results do not establish whether the agent improves accuracy.
See [evaluation](#evaluation) for the scoring procedure.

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

**Giving an answer is not the same as being right.** The scoring procedure hides which system wrote each answer. Until scoring is complete, this does not say which questions justify the agent's extra calls. Plain RAG cannot
reach papers outside its index, so its 0/10 there is expected.

Also measured: [how well search finds things](RETRIEVAL.md) and [how well PDFs are read](PARSING_QA.md).

## Connect a provider in the browser

On Windows, start the app from this folder with Python 3.12 or 3.13 and uv.

```powershell
uv sync --locked
$env:RPA_PLAIN_PDF = "true"
$env:RPA_DEFAULT_LOCAL = "true"
$env:RPA_LOCAL_ONLY = "false"
uv run rpa ingest  # first launch only
uv run rpa serve --host 127.0.0.1 --port 8000
```

Open [RPA](http://127.0.0.1:8000). Choose [Groq](https://console.groq.com/keys) or
[Gemini](https://aistudio.google.com/apikey) and enter the matching key, or continue with local search.
RPA checks model access before it starts a session. The browser uses GPT-OSS 120B on Groq and
Gemini 3.5 Flash Lite on Google. Account quotas and billing still apply. Use Library to find papers by
title, year or ID. Select two to draft a comparison. Download an answer as Markdown to keep its sources.

### Privacy and deployment

- The provider receives the key, questions and selected passages. Agent mode can also send search terms
  to arXiv. Only enter a key on a trusted RPA server. Use HTTPS outside localhost.
- The server holds provider keys in memory. A random session token and recent questions are in browser
  session storage. Sign out to revoke the token. Closing a tab alone leaves the server session until expiry.
  In-flight requests may finish. Traces with questions, answers and passages remain on disk until pruned.
- Set `RPA_TRACE_DAYS` for retention. Exclude Authorization, X-Provider-Key and X-RPA-Session headers
  from logs. Use `RPA_API_KEYS` to restrict server access independently of provider keys.
- `RPA_DEFAULT_LOCAL=true` keeps API requests without provider sessions local. `RPA_LOCAL_ONLY=true`
  disables provider login entirely. For server-managed CLI calls use `RPA_MODEL=groq/openai/gpt-oss-120b`
  with `GROQ_API_KEY`, or `RPA_MODEL=gemini-3.5-flash-lite` with `GEMINI_API_KEY`.
- This deployment uses a single application process. Session tokens expire after 60 minutes by default.
  The default capacity is 128 sessions, four simultaneous validation requests and four simultaneous questions,
  with up to two active questions per browser session.
  Use an external Qdrant service for shared indexing. Before adding app replicas, move session storage,
  quotas and cancellation to coordinated services and verify isolation under load.

## Run locally without an API key

On Windows with Python 3.12 or 3.13 and uv, run the following in PowerShell from the project folder.

```powershell
uv sync --locked
$env:RPA_PLAIN_PDF = "true"
$env:RPA_LOCAL_ONLY = "true"
uv run rpa ingest
uv run rpa serve --host 127.0.0.1 --port 8000
```

Open [RPA](http://127.0.0.1:8000). The first ingestion downloads PDFs and an embedding model. On later
starts set the same two variables and run the serve command. Stop the server before rebuilding its embedded
index. Use `/readyz` to check that the index contains passages.

Local-only mode returns matching excerpts with page links. It can compare passages from named papers,
but it cannot synthesize a conclusion or discover new papers. Try "Which embedding model did Voyager use
for its skill library?" Select a numbered reference to open the original page. Verification checks that the
words occur there. It does not establish that the selected passage answers every part of your question.

The lightweight PDF reader uses embedded text and page numbers. For section outlines and reconstructed
tables use the default Docling reader. Each reader has its own index, so run ingestion again after switching.
The server reports both settings at `/v1/capabilities`. Local-only mode applies to all answer modes and
disables the paid comparison runner. Remove both overrides before following the model-backed setup.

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
[`config.py`](../src/rpa/config.py) can be changed with an `RPA_` variable or in `.env`.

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
| `not_found` | The search found no supporting passage |
| `unsupported` | No quote could be verified. Do not rely on it. |

### The web page

The map on the right has one cell for each page of each paper. While a question is being answered, a route is drawn
through the pages that were read, and the pages that were quoted turn orange. Choose a quote to see the real page with
the words marked on it, or any cell to read that page. Type `@` to pick a paper by name.

## What to be careful about

- A verified quote proves that the words are in the paper. It does not prove that the sentence citing them is right.
- Numbers from tables need checking against the PDF. Rows that were parsed together or lost their label are
  detected and flagged, but a wrong label is not. [Details](PARSING_QA.md).
- arXiv sometimes refuses searches from shared cloud addresses. RPA waits and retries, then says that new papers could
  not be checked.
- Traces in `runs/` hold questions and passages from papers. The Docker setup deletes them after 30 days; otherwise they
  are kept until you set `RPA_TRACE_DAYS`.
- API keys are shared secrets. The spending limit covers the whole server, not each key.
- Run one copy of the server. The arXiv request limit and the daily spending limit are kept inside one process.

## Evaluation

[`evals/questions.yaml`](../evals/questions.yaml) holds 10 single-fact questions, 10 comparisons, and 10 that need a paper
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

To run the first step on GitHub, add the repository secret `GEMINI_API_KEY`, start the **Evaluation** workflow, and
download its `eval-run` artifact. It tries one question before paying for the rest, and removes the papers' text from
the traces.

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

Use `/healthz` for process liveness and `/readyz` to check the index before routing traffic. Neither probe
calls the model. Run one server process per data directory. Spending counters, concurrency limits and stream
cancellation live in that process. In-flight requests can finish after the spending threshold is reached.

Keep the runs volume private. Local traces include error details that the HTTP API omits. API responses
use `Cache-Control: no-store`. Disable proxy buffering on the stream endpoint and omit query strings from
proxy logs because page requests can include quoted passages.

Choose a server model with `RPA_MODEL`. The [model adapters](../src/rpa/llm.py) support Gemini, Groq and Claude. Provider quotas, prices and retention policies depend on the account. Reported costs use list prices.

## Development

```bash
uv run pytest && uv run ruff check && uv run ruff format --check && uv run mypy
```

The web page is in `web/` (React, TypeScript, Vite). Its built files are kept in `src/rpa/static`, so running RPA does
not need Node. After changing it, build it and commit both. `npm run dev` works against a running `rpa serve`.

```bash
cd web && npm ci && npm test && npm run build
```

The tests need no network, API key, or papers. [`docs/PLAN.md`](PLAN.md) records the design and why it was chosen.

## Data and terms

RPA keeps to the [arXiv API terms](https://info.arxiv.org/help/api/tou.html): one connection, at least 3 seconds
between requests, and cached results. Papers belong to their authors, so PDFs and their text stay in `data/`, which is
never committed.

Thank you to arXiv for use of its open access interoperability.
