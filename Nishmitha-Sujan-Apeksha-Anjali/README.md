<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
  <img src="docs/assets/logo-light.svg" alt="CiteFold" width="330">
</picture>

### Ask a paper. Get the page.

Ask a question about research papers. CiteFold decides where to look, answers with quotes,<br>
and marks each quote on the original PDF page.

[![CI](https://github.com/BSujanK/CiteFold/actions/workflows/ci.yml/badge.svg)](https://github.com/BSujanK/CiteFold/actions/workflows/ci.yml)
[![Python 3.12 | 3.13](https://img.shields.io/badge/python-3.12%20%7C%203.13-3776ab?logo=python&logoColor=white)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-ff5924)](LICENSE)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

**[Try it live](https://citefold.vercel.app/)** &nbsp;·&nbsp;
[Quick start](#quick-start) &nbsp;·&nbsp;
[How it works](#how-it-works) &nbsp;·&nbsp;
[Results](#results) &nbsp;·&nbsp;
[Guide](docs/GUIDE.md)

<a href="https://citefold.vercel.app/#example"><img src="docs/assets/demo.gif" alt="The live demo: asking how MemGPT manages its own memory, then the matching lines highlighted on page 3 of the paper" width="100%"></a>

<sub>The demo on the <a href="https://citefold.vercel.app/#example">live site</a>. No sign-in or key needed to watch it.</sub>

</div>

**Team:** Nishmitha Vijay, B Sujan Kumar, Apeksha Sanjay Hudali and Anjali

**Source:** https://github.com/BSujanK/CiteFold

A chatbot can give you a citation that looks right and isn't. CiteFold only calls an answer *answered* when every quote
in it has been found, word for word, in the passage it cites. Then it opens the page so you can read around the quote.

## Highlights

- **Every quote is checked in code.** A quote that isn't in the source is marked, and the answer is downgraded.
- **You see the real page.** Click a quote and the PDF opens with those lines highlighted.
- **It chooses where to look.** An agent can search the index, read a whole section, or search arXiv for papers you don't
  have, within limits on steps, time and cost.
- **It works without an API key.** Local search returns matching passages with page links. Connect Gemini, Groq or Claude
  for written answers.
- **It is measured against plain RAG.** 30 questions, the same search and the same model for both. [See the results](#results).
- **Every run leaves a trace.** Each step is recorded with its tokens, seconds and cost.

## Quick start

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), Python 3.12 or 3.13, and about 3 GB of disk. No API key.

```bash
git clone https://github.com/BSujanK/CiteFold.git
cd CiteFold
uv sync --locked
```

Create a file named `.env` in that folder with these two lines:

```dotenv
RPA_PLAIN_PDF=true
RPA_LOCAL_ONLY=true
```

Download and index the 25 papers. This took about three minutes on a clean 4-core Linux machine, and you only do it once.

```bash
uv run rpa ingest
```

Start the app and open [localhost:8000](http://127.0.0.1:8000).

```bash
uv run rpa serve
```

The command-line tool is called `rpa`, short for *research paper assistant*, the project's first name.

### Turn on written answers

In `.env`, replace `RPA_LOCAL_ONLY=true` with `RPA_DEFAULT_LOCAL=true` and restart. The app then lets you sign in with your own
[Gemini](https://aistudio.google.com/apikey) or [Groq](https://console.groq.com/keys) key. The key is held in the server's memory for
that session and is not written to disk.

To use the command line instead, put the key in `.env` as `GEMINI_API_KEY` and ask:

```bash
uv run rpa ask "How do LongMemEval and LoCoMo differ in the way they evaluate agent memory?"
```

[The guide](docs/GUIDE.md) covers Docker, the Docling reader, and using your own papers.

### What each version can do

| | Written answers | Searches arXiv | Search method |
| --- | :---: | :---: | --- |
| [Live demo](https://citefold.vercel.app/), no key | No | No | Keywords |
| Live demo, with your key | Yes | No | Keywords |
| On your machine, no key | No | No | Meaning and keywords |
| On your machine, with a key | Yes | Yes | Meaning and keywords |

The agent described below runs in the full version, on your machine or your server. The live demo makes one search and,
if you connect a model, one model call.

## How it works

```mermaid
flowchart LR
    Q([Question]) --> R{Router}
    R -->|easy| P[Plain RAG<br/>one search, one answer]
    R -->|hard| A[Agent]
    P -->|not found| A
    A <--> T1[Search the index]
    A <--> T2[Read a section]
    A <--> T3[Search arXiv]
    P --> V[Check every quote<br/>against its source]
    A --> V
    V --> O([Answer, with<br/>highlighted pages])
```

1. **Reading.** [Docling](https://github.com/docling-project/docling) turns each PDF into sections, paragraphs and tables. A lighter
   reader, used in the quick start, takes the text page by page.
2. **Searching.** [Qdrant](https://github.com/qdrant/qdrant) combines search by meaning with search by keyword.
3. **Deciding.** The router sends easy questions to plain RAG. The agent, built with [LangGraph](https://github.com/langchain-ai/langgraph),
   handles the rest. It grades its first results and rewrites a weak search once.
4. **Checking.** Code compares each quote with its source. The model gets one chance to fix a bad quote.

By default the agent stops after 5 tool calls, 240 seconds or $0.75, whichever comes first, and answers from what it has.

| Part | Code |
| --- | --- |
| Reading PDFs | [`parsing.py`](src/rpa/parsing.py), [`structure.py`](src/rpa/structure.py), [`plain_pdf.py`](src/rpa/plain_pdf.py) |
| Search | [`index.py`](src/rpa/index.py), [`embed.py`](src/rpa/embed.py) |
| Plain RAG, agent and router | [`baseline.py`](src/rpa/baseline.py), [`agent.py`](src/rpa/agent.py), [`router.py`](src/rpa/router.py) |
| The agent's tools | [`tools.py`](src/rpa/tools.py), [`arxiv.py`](src/rpa/arxiv.py) |
| Passages without a model | [`local.py`](src/rpa/local.py) |
| Quote check and page highlights | [`answer.py`](src/rpa/answer.py), [`pages.py`](src/rpa/pages.py) |
| Models | [`gemini.py`](src/rpa/gemini.py), [`groq.py`](src/rpa/groq.py), [`llm.py`](src/rpa/llm.py) |
| Server and web page | [`api.py`](src/rpa/api.py), [`web/`](web/src) |
| Live demo | [`deploy/vercel/`](deploy/vercel) |

The [design record](docs/PLAN.md) gives the reasons behind these choices.

## Results

### Does the agent beat plain RAG?

All 30 test questions ran through both systems on Gemini 3.5 Flash-Lite on 24 December 2026. The figures are medians for
one question.

| Question type | System | Gave an answer | Time | Tokens | List price |
| --- | --- | ---: | ---: | ---: | ---: |
| Single fact | Plain RAG | 10/10 | 2.2 s | 4,171 | $0.0026 |
| | Agent | 10/10 | 7.6 s | 15,392 | $0.0057 |
| Comparison | Plain RAG | 10/10 | 6.7 s | 5,361 | $0.0055 |
| | Agent | 10/10 | 10.4 s | 32,730 | $0.0134 |
| Needs a new paper | Plain RAG | 0/10 | 2.0 s | 4,062 | $0.0022 |
| | Agent | 8/10 | 52.6 s | 37,713 | $0.0118 |

> [!IMPORTANT]
> **Giving an answer is not the same as being right.** The answers have not been scored by hand yet, so this table does not
> show which system is more accurate.

What it does show:

- For single facts and comparisons, both systems answered everything, and the agent used 4 to 6 times the tokens. It has
  to win on quality to be worth that. Scoring will tell.
- For papers outside the index, only the agent can answer, because plain RAG has no way to reach them.

The [questions](evals/questions.yaml), [answers and traces](https://github.com/BSujanK/CiteFold/tree/main/evals/results/2026-12-24-gemini-3.5-flash-lite/) are in this repository.
[How to score them](docs/GUIDE.md#evaluation).

### How well does search find things?

Each of 36 facts was looked up twice, once in the paper's own words and once in plain language. A lookup counts as found when
the fact is in the top 8 passages.

| Method | Found | Time |
| --- | ---: | ---: |
| By meaning only | 43/72 | 32 ms |
| By keyword only | 46/72 | 5 ms |
| **Both combined, used here** | **54/72** | **29 ms** |
| Both, then reranked | 53/72 | about 800 ms |

CiteFold uses the top 12 passages, which finds 59 of 72. [The full study](docs/RETRIEVAL.md) used the Docling index.

## Limitations

- **A real quote can still be used to support a wrong claim.** Read the lines around it before you rely on an answer.
- **Check numbers from tables against the PDF.** Merged rows are detected and flagged, but a wrong row label is not.
  [What was found](docs/PARSING_QA.md).
- **Without a model you get passages, not answers.** Questions that name a paper and a specific term work best. Comparisons are weak.
- Formulas and text inside figures are not read reliably.
- arXiv sometimes refuses searches from shared cloud addresses. CiteFold retries, then tells you that it could not check.
- Run one copy of the server. Spending limits and sessions are kept in one process.

## Privacy

Without a key, questions stay on the server you use: yours, or the live demo's. With one, the provider you choose receives
your question and the passages found for it, and the agent may send search terms to arXiv. Your own server also keeps traces of questions and answers in `runs/`.
[Details and retention settings](docs/GUIDE.md#privacy-and-deployment).

## Contributing

[Open an issue](https://github.com/BSujanK/CiteFold/issues) for a bug or a wrong answer. For a wrong answer, include the question and the
page where the right answer is. Leave out API keys and anything private.

Before you send a pull request, run the checks that CI runs. They need no network, key or papers.

```bash
uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest
```

```bash
cd web && npm ci && npm test && npm run build
```

The second command also rebuilds `src/rpa/static`. Commit it with any change to `web/`.

## Credits

Made by Nishmitha Vijay, B Sujan Kumar, Apeksha Sanjay Hudali and Anjali.

The papers belong to their authors; [see the list](corpus/papers.yaml). The demo shows
[MemGPT](https://arxiv.org/abs/2310.08560) by Charles Packer and co-authors, used under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) with highlights added. Thank you to arXiv for use of its open access
interoperability.

## License

CiteFold's code is under the [MIT License](LICENSE). That does not cover the papers, or the fonts and libraries in the web page, which
keep [their own licences](web/public/licenses.txt).
