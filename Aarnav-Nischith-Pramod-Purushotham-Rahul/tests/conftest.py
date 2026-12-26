"""Offline fixtures: small made-up PDFs, a fake arXiv and a scripted model.

They test the plumbing. Nothing here measures answer quality.
"""
import json
from dataclasses import asdict, replace
from pathlib import Path

import pymupdf
import pytest

from cite_scout.config import Settings
from cite_scout.context import Context
from cite_scout.library import ingest
from cite_scout.llm import LLMResponse, ToolCall
from cite_scout.models import Paper

ALPHA = Paper("1111.00001", "AlphaNet: Learning to Fetch Passages", 2020,
              "AlphaNet fetches passages with 12 encoders.", aliases=["AlphaNet"])
BETA = Paper("1111.00002", "BetaRAG: Checking Retrieved Passages", 2021,
             "BetaRAG checks passages with a small critic.", aliases=["BetaRAG"])
GAMMA = Paper("1111.00003", "GammaTree: Searching over Summaries", 2022,
              "GammaTree searches summaries.", aliases=["GammaTree"])
NEW = Paper("2222.00001", "DeltaBench: Testing Agents in Kitchens", 2023,
            "DeltaBench holds 640 cooking tasks for agents that work in simulated kitchens.")

FILLER = "This paragraph pads the section so that it is long enough to become a chunk of text. "


def write_pdf(path: Path, paper: Paper, refs: list[Paper]) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 60.0

    def put(text: str, bold: bool = False, size: float = 10) -> None:
        nonlocal y
        for i in range(0, len(text), 90):
            page.insert_text((50, y), text[i:i + 90], fontname="hebo" if bold else "helv", fontsize=size)
            y += 14
        y += 8

    put(paper.title, True, 16)
    put("Abstract", True, 12)
    put(paper.abstract + " " + FILLER)
    put("1 Introduction", True, 12)
    put(f"We present {paper.title}. " + FILLER * 2)
    put("2 Results", True, 12)
    put(f"{paper.title.split(':')[0]} reaches 87.5% accuracy on our benchmark. " + FILLER * 2)
    put("References", True, 12)
    for i, r in enumerate(refs, 1):
        put(f"[{i}] A. Author. {r.title}. In Proceedings, {r.year}.")
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)


class FakeArxiv:
    def __init__(self, s: Settings) -> None:
        self.s, self.network_seconds, self.downloads = s, 0.0, 0
        self.refs = {ALPHA.paper_id: [], BETA.paper_id: [ALPHA], GAMMA.paper_id: [ALPHA, BETA], NEW.paper_id: [BETA]}
        self.papers = [ALPHA, BETA, GAMMA, NEW]

    def by_ids(self, ids):
        return [replace(p, aliases=[]) for p in self.papers if p.paper_id in ids]

    def search(self, query, max_results=5, field="all"):
        words = query.lower().split()
        return [p for p in self.papers if any(w in (p.title + p.abstract).lower() for w in words)][:max_results]

    def find_named(self, name, hint=""):
        return next((p for p in self.papers if p.title.lower().startswith(name.lower())), None)

    def download(self, paper):
        path = self.s.pdf_dir / f"{paper.paper_id}.pdf"
        if not path.exists():
            self.downloads += 1
            write_pdf(path, paper, self.refs[paper.paper_id])
        return path


class FakeLLM:
    """Replies from a list, in order. An item may be text or a list of tool calls."""

    def __init__(self) -> None:
        self.script: list = []
        self.calls: list[dict] = []

    def chat(self, messages, tools=None, json_mode=False):
        self.calls.append({"messages": list(messages), "tools": tools})
        item = self.script.pop(0)
        if isinstance(item, list):
            return LLMResponse("", item, 10, 5, raw_message={"role": "assistant", "content": ""})
        return LLMResponse(item, [], 10, 5, raw_message={"role": "assistant", "content": item})

    def tool_message(self, call: ToolCall, content: str):
        return {"role": "tool", "tool_name": call.name, "content": content}


@pytest.fixture
def settings(tmp_path):
    manifest = tmp_path / "corpus.json"
    manifest.write_text(json.dumps([
        {k: v for k, v in asdict(p).items() if k in ("paper_id", "title", "aliases", "alt_titles")}
        for p in (ALPHA, BETA, GAMMA)]))
    return Settings(embed_backend="hash", pdf_parser="pymupdf", arxiv_delay=0,
                    data_dir=tmp_path / "data", manifest=manifest)


@pytest.fixture
def ctx(settings):
    arxiv = FakeArxiv(settings)
    ingest(settings, arxiv, log=lambda *_: None)
    context = Context.open(settings)
    context.arxiv, context.llm = arxiv, FakeLLM()
    context.start()
    yield context
    context.retriever.base.client.close()
