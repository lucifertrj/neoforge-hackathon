"""`rpa eval ...`"""

from datetime import date
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from ..config import Settings, get_settings
from . import questions as q_
from . import report as report_
from . import scoring
from .run import ARMS, QUESTIONS, Arm, Row, Run, run

app = typer.Typer(no_args_is_help=True)
console = Console()
Folder = Annotated[Path, typer.Argument(help="Folder of the run, such as eval_runs/2026-12-24.")]


@app.command()
def retrieval(queries: Path = Path("evals/retrieval_dev.yaml")) -> None:
    """Compare retrieval methods on the tuning queries. Needs no API key."""
    from ..service import open_index
    from .retrieval import compare, load

    settings = get_settings()
    table = Table("Method", "Keyword queries", "Plain queries", "All", "Mean reciprocal rank", "ms per query")
    found = load(queries)
    each = len(found) // 2
    for s in compare(open_index(settings), found, settings):
        kinds = [f"{s.found.get(k, 0)}/{each}" for k in ("keywords", "plain")]
        table.add_row(s.name, *kinds, f"{sum(s.found.values())}/{s.total}", f"{s.mrr:.2f}", f"{s.ms:.0f}")
    console.print(table)


@app.command()
def check(
    quotes: Annotated[bool, typer.Option(help="Also check the gold quotes; this parses the papers.")] = True,
) -> None:
    """Check the question file: counts, papers, and that every gold quote is in its paper."""
    from ..library import load_manifest
    from ..service import open_library

    settings, found = get_settings(), q_.load(QUESTIONS)
    bad = q_.structure_problems(found, {p.paper_id for p in load_manifest(settings.corpus_file)})
    if quotes:
        bad += q_.evidence_problems(found, open_library(settings))
    for line in bad:
        console.print(f"[red]{escape(line)}[/]")
    console.print(f"{len(found)} questions, {len(bad)} problems.")
    raise typer.Exit(1 if bad else 0)


@app.command(name="run")
def run_(
    folder: Annotated[Path | None, typer.Argument(help="Where to keep the results.")] = None,
    arms: Annotated[str, typer.Option(help="Comma-separated.")] = ",".join(ARMS),
    only: Annotated[str, typer.Option(help="Question IDs, comma-separated.")] = "",
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask before spending money.")] = False,
) -> None:
    """Answer the questions with every system. Run it again to continue after a stop or a failure."""
    from ..service import Assistant

    store = Run(folder or Path("eval_runs") / date.today().isoformat())
    settings: Settings = get_settings().model_copy(update={"runs_dir": store.folder / "traces"})
    if settings.local_only:
        raise ValueError("provider comparisons are disabled in local-only mode")
    chosen = [a.strip() for a in arms.split(",")]
    if unknown := set(chosen) - set(ARMS):
        raise ValueError(f"unknown system: {', '.join(unknown)}")
    wanted = {i.strip() for i in only.split(",") if i.strip()}
    found = [q for q in q_.load(QUESTIONS) if not wanted or q.id in wanted]
    if missing := wanted - {q.id for q in found}:
        raise ValueError(f"unknown questions: {', '.join(sorted(missing))}")
    ceiling = len(found) * settings.max_cost_usd * len(set(chosen) & {"rag", "agent"})
    if not yes:
        typer.confirm(
            f"This makes paid calls to {settings.model} for {len(found)} questions. New work stops for a question "
            f"once it has cost ${settings.max_cost_usd:.2f}, so it should cost "
            f"about ${ceiling:.0f} at most. Continue?",
            abort=True,
        )
    store.start(settings, QUESTIONS)
    run(Assistant(settings), found, store, [a for a in ARMS if a in chosen], _progress)
    failed = [r.key for r in store.rows() if not r.result]
    if failed:
        console.print(f"[red]{len(failed)} failed: {', '.join(failed)}.[/] Run the same command again to retry them.")
        raise typer.Exit(1)
    spent = sum(r.result.usage.cost_usd for r in store.rows() if r.result)
    console.print(f"Saved in {store.folder}. Answers cost ${spent:.2f}. Next: rpa eval score {store.folder}")


def _progress(row: Row) -> None:
    r = row.result
    text = (
        f"{r.answer.status}, {r.tool_calls} calls, {r.seconds:.0f} s, ${r.usage.cost_usd:.3f}"
        if r
        else f"FAILED: {row.error}"
    )
    console.print(f"{row.question_id} {row.arm}: {escape(text)}")


@app.command()
def score(
    folder: Folder, closed_book: Annotated[bool, typer.Option(help="Score the no-papers answers too.")] = False
) -> None:
    """Score the answers by hand, without seeing which system wrote them. Stop with q and come back any time."""
    store, found, scores = _open(folder)
    arms: set[Arm] = {"rag", "agent", "closed_book"} if closed_book else {"rag", "agent"}
    todo = scoring.queue(found, store.rows(), scores, arms, seed=folder.name)
    for n, (q, row) in enumerate(todo, 1):
        assert row.result
        a = row.result.answer
        gold = "\n".join([f"[bold]{escape(q.gold)}[/]", *(escape(f"{e.paper}: “{e.quote}”") for e in q.evidence)])
        cites = "\n".join(escape(f"[{c.n}] {c.title}, {c.section}: “{c.quote}”") for c in a.citations)
        console.rule(f"{n} of {len(todo)}")
        console.print(Panel(gold, title=escape(q.question), title_align="left", subtitle="Gold answer"))
        console.print(Panel(f"{escape(a.text)}\n\n[dim]{cites}[/]", title=f"Answer ({a.status})", title_align="left"))
        console.print(" ".join(f"{k} = {v}." for k, v in sorted(scoring.MEANING.items())))
        choice = typer.prompt("Score, or q to stop")
        while choice not in ("0", "1", "2", "q"):
            choice = typer.prompt("Type 0, 1, 2, or q")
        if choice == "q":
            break
        note = typer.prompt("Note (optional)", default="", show_default=False)
        scores.answers[row.key] = scoring.Mark(score=int(choice), note=note)
        scoring.save(store, scores)
    left = len(scoring.queue(found, store.rows(), scores, arms, seed=folder.name))
    console.print(
        f"{left} left." if left else f"All scored. Next: rpa eval traces {folder}, then rpa eval report {folder}"
    )


@app.command()
def traces(folder: Folder) -> None:
    """Read each agent trace and say whether its tool choice was sensible. Do this after scoring the answers."""
    from ..cli import describe
    from ..trace import load

    store, found, scores = _open(folder)
    if scoring.queue(found, store.rows(), scores, {"rag", "agent"}, seed=folder.name):
        typer.confirm(
            "Some answers are not scored yet, and a trace gives away which is the agent's. Go on?", abort=True
        )
    results = {r.question_id: r.result for r in store.rows() if r.arm == "agent" and r.result}
    for q in found:
        record = (
            load(results[q.id].run_id, store.folder / "traces")
            if q.id in results and q.id not in scores.tools
            else None
        )
        if record is None:
            continue
        console.rule(f"{q.id} ({q_.TYPES[q.type]})")
        console.print(f"[bold]{escape(q.question)}[/]")
        for s in record.steps:
            console.print(escape(describe(s)))
        if problem := report_.tool_use(record).problem(q):
            console.print(f"[yellow]Worth a look: {escape(problem)}[/]")
        choice = typer.prompt("Sensible? y, n, or q to stop")
        while choice not in ("y", "n", "q"):
            choice = typer.prompt("Type y, n, or q")
        if choice == "q":
            break
        note = typer.prompt("Note (optional)", default="", show_default=False)
        scores.tools[q.id] = scoring.ToolMark(sensible=choice == "y", note=note)
        scoring.save(store, scores)


@app.command()
def report(folder: Folder, out: Annotated[Path | None, typer.Option(help="Where to write it.")] = None) -> None:
    """Write the comparison from the scores so far."""
    store, found, scores = _open(folder)
    path = report_.save(store, report_.write(store, found, scores), out)
    console.print(f"Wrote {path}")


def _open(folder: Path) -> tuple[Run, list[q_.Question], scoring.Scores]:
    store = Run(folder)
    if not store.config:
        raise ValueError(f"{folder} does not hold an evaluation run")
    now = q_.fingerprint(QUESTIONS)
    if not q_.matches_fingerprint(QUESTIONS, store.config["questions"]):
        raise ValueError(f"evals/questions.yaml has changed since {folder} was run, so its answers cannot be scored")
    scores = scoring.load(store)
    if scores.questions and not q_.matches_fingerprint(QUESTIONS, scores.questions):
        raise ValueError("the scores belong to a different question file")
    scores.questions = now
    return store, q_.load(QUESTIONS), scores
