import json

import pytest
from typer.testing import CliRunner

from rpa.answer import Evidence, check
from rpa.cli import app
from rpa.library import find_section
from rpa.models import PaperMeta, ParsedPaper

from .conftest import ScriptedLLM


@pytest.mark.parametrize("question, count", [("MemGPT accuracy", 1), ("Compare MemGPT and Zep", 2)])
def test_extracts_verified_passages_without_a_provider(client, question, count):
    llm = ScriptedLLM()
    c = client(llm, local_only=True)
    assert c.get("/v1/capabilities").json()["local_only"]
    result = c.post("/v1/ask", json={"question": question}).json()
    assert result["mode"] == "local" and not llm.calls
    citations = result["answer"]["citations"]
    assert len({item["paper_id"] for item in citations}) == count
    assert all(item["verified"] and item["page"] for item in citations)


def test_unknown_topic_does_not_invent_support(client):
    result = client(local_only=True).post("/v1/ask", json={"question": "xyzzyqwx"}).json()
    assert result["answer"]["status"] == "not_found"


def test_no_sections():
    paper = ParsedPaper(meta=PaperMeta(paper_id="1", title="x"), pages=1, sections=[], chunks=[])
    assert find_section(paper, "Introduction") is None


@pytest.mark.parametrize("args", [["--workers", "0"], ["--only", "unknown"]])
def test_invalid_ingest_arguments(args):
    assert CliRunner().invoke(app, ["ingest", *args]).exit_code == 2


def test_empty_collection_is_not_ready(client, box):
    for key in box.papers:
        box.index.remove(key)
    assert client().get("/readyz").status_code == 503


@pytest.mark.parametrize("status", ["invalid", [], None])
def test_invalid_provider_status_does_not_crash(status):
    answer, problems = check(json.dumps(dict(status=status, answer="x", citations=[])), Evidence())
    assert answer.status == "unsupported" and problems


def test_pdf_discretionary_breaks_do_not_change_quotes():
    from rpa.answer import quote_in

    assert quote_in("physical memory and disk", "physical mem\x02ory and disk")
    assert not quote_in("achieved 94.8%", "achieved 94\x008%")


def test_trace_tool_argument_names(tmp_path):
    from rpa.trace import Trace

    with Trace("q", "agent", tmp_path) as trace, trace.step("tool", "unknown", name="x", kind="y") as step:
        assert step.name == "unknown" and step.input == {"name": "x", "kind": "y"}


def test_local_only_blocks_paid_evaluation(client, tmp_path):
    from rpa.evaluation.run import Run, run

    assistant = client(local_only=True).app.state.assistant
    with pytest.raises(ValueError, match="disabled"):
        run(assistant, [], Run(tmp_path), ["agent"], lambda row: None)
