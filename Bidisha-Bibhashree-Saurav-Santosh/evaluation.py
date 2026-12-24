"""Command-line entry point for the Recall evaluation suite."""
from __future__ import annotations

import argparse
import logging
import subprocess
import sys
from pathlib import Path

from eval import dataset_loader, report_generator, runner
from eval.adapters import ADAPTERS

ROOT = Path(__file__).resolve().parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Recall evaluation")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("generate-data").add_argument("--overwrite", action="store_true")
    for name in ("validate-data", "test", "report"):
        commands.add_parser(name)
    run = commands.add_parser("run")
    run.add_argument("--suite", choices=["synthetic", "longmemeval", "all"], default="synthetic")
    run.add_argument("--approaches", nargs="+", choices=list(ADAPTERS), default=list(ADAPTERS))
    run.add_argument("--limit", type=int, help="only the first N questions")
    run.add_argument("--lme-path", type=Path, default=ROOT / "data" / "longmemeval_s_cleaned.json")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        logging.warning("python-dotenv not installed; .env is ignored")

    try:
        if args.command == "generate-data":
            for path in dataset_loader.generate(overwrite=args.overwrite):
                print("wrote", path)
        elif args.command == "validate-data":
            problems = dataset_loader.validate(*dataset_loader.load())
            print("\n".join(problems) or "Dataset is valid.")
            return 1 if problems else 0
        elif args.command == "test":
            return subprocess.call([sys.executable, "-m", "pytest", "eval/tests", "-q"], cwd=ROOT)
        else:
            if args.command == "run":
                if args.suite in ("synthetic", "all"):
                    runner.run_synthetic(args.approaches, args.limit)
                if args.suite in ("longmemeval", "all"):
                    runner.run_longmemeval(args.approaches, args.lme_path, args.limit)
            report_generator.generate(runner.RESULTS)
            print("Reports written to", runner.RESULTS)
    except (FileNotFoundError, FileExistsError, ValueError) as exc:
        print("Error:", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
