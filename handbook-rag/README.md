## Team
- Sahana B M
- Sanchitha
- Yohitha Reddy
- Abhilasha J M

# Handbook assistant that cites its sources

A small RAG app that answers questions from a company handbook, links the sections it used, and says "I don't know." when the handbook has no answer. It uses FastEmbed (local embeddings), Qdrant (local index) and Ollama (llama3.2), all free and local.

## Quick start
Needs Python 3.10+ and [Ollama](https://ollama.com). No API key. Run `ollama pull llama3.2` first.

    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    # optional: copy .env.example to .env to change settings
    python -m handbook_rag.ingest sample_handbook
    python -m handbook_rag.rag "Who approves expense claims?"

The first run downloads the embedding model. `sample_handbook/` is made-up demo data, so its source links do not open real pages.

## Use the GitLab handbook

    git clone --depth 1 https://gitlab.com/gitlab-com/content-sites/handbook.git data/handbook
    python -m handbook_rag.ingest data/handbook/content --folders handbook/finance handbook/total-rewards

`eval/questions.json` has 40 questions: 30 answerable from the Global Travel and Expense Policy page and 10 unanswerable. Index at least `handbook/finance`:

    python -m handbook_rag.ingest data/handbook/content --folders handbook/finance
    python -m handbook_rag.evaluate

These questions do not work with `sample_handbook`.

## Experiments
Change one thing at a time and rerun the evaluation:
- Chunk size: set `CHUNK_CHARS` in `.env`, then index again.
- Contextual retrieval: add `--contextual` when indexing (one slow local LLM call per page).
- Retrieval only, no LLM calls: `python -m handbook_rag.evaluate --retrieval-only`

Faithfulness is judged by a simple LLM yes/no check, not Ragas.

## Not yet done
Hybrid search, reranking, Ragas and access-level filtering.

## Tests

    pytest
## Results
Index: GitLab handbook, finance folder (858 chunks). Model: llama3.2.

- Retrieval hit rate (top 5): 27/30
- Faithfulness: 18/29
- Refusal accuracy: 9/10
