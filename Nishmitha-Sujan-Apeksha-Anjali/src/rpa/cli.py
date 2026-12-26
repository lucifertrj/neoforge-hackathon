"""Command line."""

import logging
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from .config import get_settings
from .evaluation.cli import app as eval_app
from .models import Result
from .trace import Step, TraceRecord, load

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Research paper assistant.")
app.add_typer(eval_app, name="eval", help="Measure the agent against plain RAG.")
console = Console()
_LOOPBACK = ("127.0.0.1", "localhost", "::1")
_STATUS = {
    "answered": "[green]answered[/]",
    "partial": "[yellow]partial: some of this could not be supported[/]",
    "not_found": "[yellow]not found in the papers[/]",
    "unsupported": "[red]unsupported: no quote could be verified, do not rely on this[/]",
}


@app.command()
def ingest(
    workers: Annotated[int, typer.Option(min=1, help="Papers to parse at once; each needs about 3 GB of memory.")] = 1,
    only: Annotated[list[str] | None, typer.Option(help="Just these arXiv IDs.")] = None,
) -> None:
    """Download, parse and index the papers in the corpus file."""
    from .ingest import index_all, parse_all
    from .library import load_manifest

    settings = get_settings()
    papers = [p for p in load_manifest(settings.corpus_file) if not only or p.paper_id in only]
    if only and (missing := set(only) - {p.paper_id for p in papers}):
        raise typer.BadParameter(f"Unknown paper IDs: {', '.join(sorted(missing))}")
    good, bad = [], 0
    for n, (paper, problem) in enumerate(parse_all(settings, papers, workers), 1):
        bad += bool(problem)
        outcome = f"[red]{escape(problem)}[/]" if problem else "ok"
        console.print(f"{n}/{len(papers)} {escape(paper.label)}: {outcome}")
        if not problem:
            good.append(paper)
    if not good:
        console.print("[red]No papers were parsed. The existing index was left untouched.[/]")
        raise typer.Exit(1)
    total = index_all(settings, good, lambda p, n: console.print(f"indexed {escape(p.label)}: {n} passages"))
    console.print(f"The index holds {total} passages." + (f" [red]{bad} papers failed.[/]" if bad else ""))
    raise typer.Exit(1 if bad else 0)


@app.command()
def ask(
    question: str,
    mode: Annotated[str, typer.Option(help="auto, rag, or agent")] = "auto",
    json_output: Annotated[bool, typer.Option("--json", help="Print the full result as JSON.")] = False,
) -> None:
    """Ask a question."""
    from .service import Assistant

    show = None if json_output else lambda s: console.print(f"[dim]{escape(describe(s))}[/]")
    result = Assistant(get_settings()).ask(question, mode, show)  # type: ignore[arg-type]
    if json_output:
        print(result.model_dump_json(indent=2))
    else:
        print_result(result)


@app.command()
def trace(run_id: Annotated[str, typer.Argument(help="A run ID, or 'last'.")] = "last") -> None:
    """Show every step of a past run."""
    runs = get_settings().runs_dir
    if run_id == "last":
        run_id = max((p.stem for p in runs.glob("*.json")), default="")
    record = load(run_id, runs)
    if record is None:
        console.print("No such run.")
        raise typer.Exit(1)
    print_trace(record)


@app.command()
def inspect(paper_id: str, out: Annotated[Path, typer.Option()] = Path("data/inspect")) -> None:
    """Write a page that shows each PDF page beside what was extracted from it."""
    from .inspection import write_page
    from .library import load_manifest
    from .models import PaperMeta
    from .service import open_library

    settings = get_settings()
    library = open_library(settings)
    known = {p.paper_id: p for p in load_manifest(settings.corpus_file)}
    meta = known.get(paper_id) or PaperMeta(paper_id=paper_id, title=paper_id)
    pdf = library.arxiv.download_pdf(paper_id, library.root / "pdf")
    console.print(f"Wrote {write_page(library.get(meta), pdf, out / f'{paper_id}.html')}")


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Run the web page and the HTTP API."""
    import uvicorn

    from .api import create_app

    if host not in _LOOPBACK and not get_settings().api_key_set:
        console.print("[red]Refusing to listen beyond this machine without API keys. Set RPA_API_KEYS.[/]")
        raise typer.Exit(2)
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("rpa").setLevel(logging.INFO)
    # Access logs include query strings, which may contain private paper quotes.
    uvicorn.run(create_app(), host=host, port=port, access_log=False)


def describe(s: Step) -> str:
    """One line for one step."""
    detail = ""
    if s.kind == "tool":
        found = s.output.get("passages", [])
        papers = ", ".join(dict.fromkeys(p["paper"] for p in found))
        detail = f"({', '.join(map(repr, s.input.values()))}): " + (
            f"{len(found)} passages from {papers}" if found else s.output.get("message", "")[:120]
        )
    elif s.kind == "model":
        calls = s.output.get("tool_calls")
        detail = ": " + (", ".join(c["name"] for c in calls) if calls else "wrote the answer")
        detail += f" ({s.input['stop_reason']})" if s.input.get("stop_reason") else ""
    elif s.kind == "grade":
        detail = f": {s.output.get('verdict', 'no verdict')}. {s.output.get('reason', '')}"
    elif s.kind == "route":
        detail = f": {s.output.get('route', '')}. {s.output.get('reason', '')}"
    elif s.kind == "verify":
        detail = f": {s.output.get('verified')} of {s.output.get('citations')} quotes found in their source"
    return f"{s.i}. {s.name}{detail} [{s.seconds:.1f}s]" + (f" FAILED {s.error}" if s.error else "")


def print_result(r: Result) -> None:
    console.print(f"\n{escape(r.answer.text)}\n")
    for c in r.answer.citations:
        mark = "[green]✓[/]" if c.verified else "[red]✗ not verified[/]"
        where = f"{c.section}, p. {c.page}" if c.page else c.section
        console.print(f"{mark} \\[{c.n}] {escape(c.title)} ({escape(where)}) {c.url}\n   “{escape(c.quote)}”")
        if c.warning:
            console.print(f"   [yellow]{escape(c.warning)}[/]")
    console.print(
        f"\n{_STATUS[r.answer.status]}. {r.mode}, {r.tool_calls} tool calls, {r.seconds:.1f} s, "
        f"{r.usage.total_tokens:,} tokens, ${r.usage.cost_usd:.4f}. Run {r.run_id}"
    )


def print_trace(t: TraceRecord) -> None:
    table = Table("Step", "Tokens", "Cost", title=escape(t.question), title_justify="left")
    for s in t.steps:
        table.add_row(escape(describe(s)), f"{s.usage.total_tokens:,}", f"${s.usage.cost_usd:.4f}")
    console.print(table)
    if t.error:
        console.print(f"[red]{escape(t.error)}[/]")
    if t.result:
        print_result(t.result)


def main() -> None:
    """Expected problems end with one line, not a stack trace."""
    from .index import IndexNotReady
    from .llm import LLMError

    try:
        app()
    except (IndexNotReady, LLMError, ValueError, FileNotFoundError) as e:
        console.print(f"[red]{escape(str(e))}[/]")
        sys.exit(1)
