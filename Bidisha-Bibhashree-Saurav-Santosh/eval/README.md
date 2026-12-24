# Evaluation (Member 4)

## Run it (PowerShell, from the project root)
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r eval/requirements-eval.txt
python evaluation.py generate-data   # add --overwrite to replace other data
python evaluation.py validate-data
python evaluation.py test
python evaluation.py run --suite synthetic
python evaluation.py report
```
If activation is blocked: `Set-ExecutionPolicy -Scope Process RemoteSigned`.

For real answers put `GEMINI_API_KEY` and `GEMINI_MODEL` (the model your team uses) in `.env`.
Keep `.env` out of Git. On free-tier rate limits, set `EVAL_DELAY_SECONDS=10` and try `--limit 5`.

## Connect the team's memory code
`eval_bridge.py` in the project root is a placeholder that reports NOT CONNECTED. Copy the team's
files beside it and replace its code with calls to the real functions. It needs:

| Function | Does |
|---|---|
| `reset_user(user_id)` | delete that user's messages and facts |
| `index_messages(user_id, messages)` | store dicts with `role`, `text`, `timestamp` |
| `search_messages(user_id, query, limit)` | return matching message strings |
| `ingest_session(user_id, session)` | extract and ADD/UPDATE/IGNORE facts |
| `search_facts(user_id, query, limit)` | return current fact strings |

The evaluator only passes user ids starting `eval__`, so real memories are untouched.

## LongMemEval
Download `longmemeval_s_cleaned.json` (about 264 MB) into `data/`, and add it to `.gitignore`:
```powershell
curl.exe -L -o data/longmemeval_s_cleaned.json https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/main/longmemeval_s_cleaned.json
python evaluation.py run --suite longmemeval --limit 2
```
Without `--limit` it runs about 28 questions, each with a long history: fact extraction needs many
model calls and may exceed a free quota. Running a suite again replaces its earlier results.

## Mem0 (optional)
`pip install mem0ai`, set `MEM0_API_KEY`, then add `--approaches mem0` to a run.
