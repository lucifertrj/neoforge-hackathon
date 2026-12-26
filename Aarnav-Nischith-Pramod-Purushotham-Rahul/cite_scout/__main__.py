"""Command line: ingest the library, ask a question, or check the setup."""
from __future__ import annotations

import argparse
import json
import sys

from .config import Settings


def main() -> int:
    parser = argparse.ArgumentParser(prog="cite_scout")
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("ingest", help="download, parse and index the paper library")
    build.add_argument("--allow-missing", action="store_true", help="build the index even if some papers fail")
    sub.add_parser("check", help="test the model connection and look for an index")
    ask = sub.add_parser("ask", help="answer one question")
    ask.add_argument("question")
    ask.add_argument("--system", default="d", choices=["baseline", "a", "b", "c", "d", "c0"])
    ask.add_argument("--trace", action="store_true", help="print every step")
    args = parser.parse_args()
    s = Settings()

    try:
        if args.command == "ingest":
            from .library import ingest
            ingest(s, allow_missing=args.allow_missing)
        elif args.command == "check":
            from .llm import LLM
            reply = LLM(s).chat([{"role": "user", "content": "Reply with the word ready."}])
            print(f"Model {s.llm_model}: {reply.text.strip()} ({reply.seconds:.1f}s)")
            print("Index:", "found" if (s.index_dir / "meta.json").exists() else "missing, run ingest")
        else:
            from .context import Context
            from .systems import SYSTEMS
            ctx = Context.open(s)
            ctx.start()
            result = SYSTEMS[args.system](args.question, ctx)
            print(result.text)
            for e in result.cited:
                print(f"  [{e.n}] {e.title} ({e.section}) https://arxiv.org/abs/{e.paper_id}")
            t = ctx.trace
            print(f"\nroute: {result.route} | tokens: {t.prompt_tokens + t.completion_tokens} "
                  f"| {t.seconds:.1f}s")
            if args.trace:
                print(json.dumps(t.steps, indent=2, ensure_ascii=False))
    except (RuntimeError, FileNotFoundError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
