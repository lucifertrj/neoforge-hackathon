# PaperTrail

**Research, with receipts.** PaperTrail is a local-first research workspace for asking grounded questions across PDF papers. It exposes the retrieved passages and the agent's route so readers can inspect the evidence behind an answer.

## What it does

- Indexes PDFs, DOCX, PPTX, TXT, Markdown, and CSV files into local Qdrant collections for vectors, paper metadata, full-text payloads, and run history.
- Fuses dense semantic retrieval and Qdrant full-text payload matching with reciprocal rank fusion, so conceptual matches and exact technical terms both surface.
- Uses hybrid RRF for retrieval; the supplied benchmark found that cross-encoder reranking reduced multi-paper recall. Retrieved evidence exposes both the normalized score and raw `rrf_score` for inspection.
- Routes a question to semantic corpus search, a named paper section, or arXiv search.
- Allows one query rewrite after weak local retrieval and caps tool calls at five.
- Produces evidence-linked answers with page/section citations and visible vector, lexical, and fused retrieval signals when Gemini is configured.
- Builds per-paper evidence requirements for comparisons, searches again inside a paper when its evidence is missing, and reports any gap instead of asking the model to fill it.
- Scores two-paper comparisons with a fixed 30/25/25/20 winner rubric (question fit, method rigor, evidence strength, and transparency/limitations). It validates each score against citations from that paper, computes weighted totals in Python, and withholds a winner when either paper has under 75% of rubric weight supported or the score gap is under 0.5.
- Retains each passage's paper ID, chunk ID, section, page or slide, and local source URL; PDF citations open at the cited page and other source files can be downloaded from their citations.
- Records each run's retrieval route, sources, latency, and reported model token counts.
- Compares a one-pass retrieval baseline with the agent on an imported CSV question set (up to 30 questions).
- Provides API endpoints for paper uploads, semantic and lexical search, grounded research questions, paper removal, recent runs, and batch evaluation.
- Includes an integrated 3D project story, from the research-assistant backend to the PaperTrail desk, plus the benchmark-backed retrieval decision comparing dense search, hybrid RRF, and cross-encoder reranking.

PaperTrail is a locally served research workspace backed by FastAPI. The frontend is served by the same app and calls the existing local API. The Colab notebook informed the model and retrieval choices; the service runs locally and does not need Colab.

## Run locally

Python 3.11 or newer is recommended. From this directory:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

Add your Gemini key to `backend/.env` as `GOOGLE_API_KEY=...`. Keep that file private; it is ignored by Git and should only be readable by your user (`chmod 600 backend/.env`). The key is read by the backend and is never returned by the API. Without a key, local document indexing and retrieval remain available, while Gemini routing and synthesis are disabled.

Start the app from the `backend` directory with the virtual environment active:

```bash
uvicorn papertrail.main:app --reload
```

Open <http://127.0.0.1:8000> for the research desk or <http://127.0.0.1:8000/docs> for the interactive API reference. The first startup downloads the Hugging Face embedding model. Scanned PDFs need OCR before upload. Data is stored under `papertrail/data/` by default.

## Evaluation CSV

Enter up to 30 questions, one per line, in the Evaluation Lab. The frontend submits them to `POST /api/evaluate`; compare baseline and agent answers and inspect their weighted comparison output. The current interface does not claim automatic correctness scoring.

See [the retrieval algorithm selection](evaluations/retrieval-algorithm-selection.md) for the measured RRF vs. reranking comparison and evaluation limits.

## Configuration

Settings can be placed in `backend/.env` or supplied as environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `GOOGLE_API_KEY` | empty | Gemini routing, rewriting, and synthesis |
| `LYZR_API_KEY` | empty | Optional Lyzr answer synthesis key |
| `LYZR_AGENT_ID` | empty | Deployed Lyzr agent ID; required together with `LYZR_API_KEY` |
| `LYZR_USER_ID` | `papertrail-local` | Lyzr user/session identity |
| `GOOGLE_MODEL` | `gemini-3.1-flash-lite` | Gemini model name |
| `EMBEDDING_MODEL` | `sentence-transformers/all-mpnet-base-v2` | Local sentence embeddings |
| `PAPERTRAIL_DATA_DIR` | `../data` from `backend/` | Local Qdrant storage and uploaded source files |
| `QDRANT_COLLECTION` | `papertrail_papers` | Local vector collection |
| `MAX_AGENT_TOOL_CALLS` | `5` | Retrieval-call bound |

## Project layout

```text
backend/
  papertrail/       FastAPI API, agent graph, document index, local Qdrant store
  requirements.txt
  .env.example
  tests/            Retrieval and winner-rubric checks
frontend/           Responsive research desk and API controls
sample-documents/   Synthetic upload fixtures
data/               Local-only corpus and Qdrant database
```

## Notes

- PDF extraction uses selectable text; it does not run OCR. DOCX tables and paragraphs, PPTX slide text, and plain text/Markdown/CSV files are indexed locally.
- Uploaded original PDFs and the extracted index are stored locally under `data/`; they are not included in Git.
- Keep provider keys in `backend/.env` or environment variables. Never commit `.env` files. The health endpoint reports only whether each provider is configured.
- On macOS/Linux, PaperTrail restricts local data directories to owner access and source files to owner read/write access. If a key was ever committed or shared, revoke it with its provider and create a replacement.
- arXiv search requires network access from the backend.
- Evaluation runs call both answer paths for each question and can take time, especially during the initial embedding-model download.
- Opik is included in the dependency set to match the notebook's tooling; agent traces and run history are stored in Qdrant.

## Storage migration

All active paper metadata, chunks, full-text retrieval payloads, embeddings, and run history are stored in local Qdrant. On first startup after this upgrade, PaperTrail imports any existing `data/papertrail.sqlite3` records into Qdrant once and marks the migration complete. The legacy SQLite file is read only during that import and is not used for normal app operations; keep it until you have confirmed the migrated library and run history.

## Data needed

No external dataset is required to use PaperTrail. Your research documents are the RAG corpus. For evaluation, send up to 30 fact, comparison, or new-literature questions to `POST /api/evaluate` with manually checked expected answers.

## Lyzr Studio

PaperTrail uses Gemini for route planning and query rewriting. When both `LYZR_API_KEY` and `LYZR_AGENT_ID` are set, the retrieved question and passages are sent to the deployed Lyzr agent for answer synthesis. Without both values, PaperTrail uses Gemini synthesis. `LYZR_USER_ID` defaults to `papertrail-local` and can be changed for your Studio configuration. Keep all provider keys in the untracked `backend/.env` file.

## Included test corpus

The project includes a safe, fictional test corpus in `sample-documents/test-data/`:

| Fixture | Format | Subject / expected behavior |
| --- | --- | --- |
| `valid/synthetic-retrieval-benchmark.docx` | DOCX | Retrieval metrics; expected hybrid Recall@5 **0.84** and unsupported-claim rate **4%** |
| `valid/synthetic-rain-garden-study.pdf` | PDF | Urban ecology; runoff reduction **31%** and sedge infiltration **42 mm/hour** |
| `valid/synthetic-exoplanet-survey.pptx` | PPTX | Astronomy; Kappa-7 period **11.2 days**, Blue Finch photometer |
| `invalid/broken-word-document.docx` | DOCX | Invalid Office archive; should return HTTP 422 |
| `invalid/broken-research-paper.pdf` | PDF | Invalid PDF structure; should return HTTP 422 |
| `invalid/unsupported-format.bin` | BIN | Unsupported extension; should return HTTP 415 |

These documents are synthetic and are not scientific evidence. Upload the three valid fixtures to `POST /api/papers`, then ask one question per subject at `POST /api/ask` and check every returned citation against its expected value. The questions should stay within the relevant topic; asking for a value from a different subject should produce a clear evidence gap. The invalid fixtures should return HTTP 422 or HTTP 415 as listed. The API also rejects uploads over 35 MB with HTTP 413.

## API routes

- `GET /` serves the research desk.
- `GET /api/health` reports backend dependency and provider status.
- `POST /api/papers` indexes an uploaded source document; `GET /api/papers` lists the library and `DELETE /api/papers/{id}` removes a paper.
- `POST /api/ask` runs the evidence-grounded research agent.
- `POST /api/evaluate` compares baseline and agent answers over a question set; `GET /api/runs` returns recent run history.
- `GET /docs` provides FastAPI's interactive API reference.
- Responses include `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, and a restrictive `Permissions-Policy`.

## Capacity

PaperTrail currently has no accounts, session authentication, or per-user corpus separation. It is a single-host local development API, so there is no meaningful “number of people logged in” capacity figure yet. A concurrency check of `/api/health` measures only lightweight HTTP serving; it does not predict concurrent Gemini/Lyzr request capacity, which depends on provider quotas, network latency, CPU, memory, and deployment workers. Do not expose this local server to the public internet as a multi-user service without authentication, request limits, and isolated data access. See [VERIFICATION.md](VERIFICATION.md) for backend verification notes.

## Team

- Bhuvan Teja Ponakala — 1BM24AD039
- Bavisetti Maheswar — 1BM24AD011
- Nuha M N — 1BM24AD035
- NM Vjeyendranath — 1BM24AD028
- Jnanakshi — 1BM23AD025
