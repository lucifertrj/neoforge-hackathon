"""Link between the evaluator and the team's memory code. NOT CONNECTED YET.

The team's files were not supplied, so no function names are guessed here. Replace the code
below with these five functions, each calling the real implementation:

    reset_user(user_id)
    index_messages(user_id, messages)        # dicts with role, text, timestamp
    search_messages(user_id, query, limit)   # -> list of message strings (vector database)
    ingest_session(user_id, session)         # extract, then ADD / UPDATE / IGNORE
    search_facts(user_id, query, limit)      # -> list of current fact strings

Safety: reset_user deletes data. It must refuse ids that do not start with "eval__",
and should point at a separate evaluation database.
"""
from importlib.util import find_spec

_missing = [f"{m}.py" for m in ("memory_engine", "memory_store") if find_spec(m) is None]
raise ImportError(
    f"team files missing from project root: {', '.join(_missing)}" if _missing else
    "team files found, but eval_bridge.py does not call them yet")
