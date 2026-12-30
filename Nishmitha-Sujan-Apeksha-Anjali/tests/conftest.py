import json

import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient

from rpa import prompts
from rpa.api import create_app
from rpa.arxiv import ArxivUnavailable
from rpa.config import Settings
from rpa.embed import HashEmbedder
from rpa.index import PaperIndex
from rpa.library import Library
from rpa.llm import Reply, ToolCall
from rpa.models import PaperMeta, Usage
from rpa.service import Assistant
from rpa.tools import Toolbox

from .helpers import paper

MEMGPT = paper(
    ("h", "Abstract"),
    ("p", "MemGPT manages virtual context like an operating system."),
    ("h", "1 Intro"),
    ("p", "Agents forget."),
    ("h", "2 Experiments"),
    ("p", "MemGPT with GPT-4 reaches 92.5% accuracy on deep memory retrieval.", 6),
    ("h", "3 Conclusion"),
)
ZEP = paper(
    ("h", "Abstract"),
    ("p", "Zep is a temporal knowledge graph for agents."),
    ("h", "1 Intro"),
    ("h", "2 Evaluation"),
    ("p", "Zep is evaluated on LongMemEval with 500 questions.", 7),
    ("h", "3 End"),
    paper_id="2501.13956",
    title="Zep: A Temporal Knowledge Graph",
    short="Zep",
)
NEW = paper(
    ("h", "Abstract"),
    ("p", "Memory-R1 trains a memory manager."),
    ("h", "1 Intro"),
    ("h", "2 Method"),
    ("p", "The memory manager is trained with PPO and GRPO.", 4),
    ("h", "3 End"),
    paper_id="2508.19828",
    title="Memory-R1",
    short="",
)


class FakeArxiv:
    def __init__(self):
        self.down, self.queries = False, []

    def search(self, query, limit=5):
        self.queries.append(query)
        if self.down:
            raise ArxivUnavailable("rate limited")
        return [
            PaperMeta(
                paper_id="2508.19828",
                title="Memory-R1",
                authors=["S. Yan"],
                published="2025-08-27",
                abstract="We present Memory-R1, a reinforcement learning framework.",
            )
        ]


class FakeLibrary(Library):
    """Parsed papers from memory; asking for any other raises, as a missing PDF would."""

    def __init__(self):
        self._memory = {p.meta.paper_id: p for p in (MEMGPT, ZEP, NEW)}

    def parsed(self, meta):
        return meta.paper_id in self._memory


class ScriptedLLM:
    """Plays back a script for the main conversation; grading and routing have their own answers."""

    def __init__(self, *script, grades=(), route="complex", cost=0.001):
        self.script, self.grades, self.route, self.cost = list(script), list(grades), route, cost
        self.calls = []

    def call(self, *, system, messages, schema, effort, tools=None, allow_tools=True):
        usage = Usage(input_tokens=100, output_tokens=10, cost_usd=self.cost)
        if schema is prompts.GRADE_SCHEMA:
            verdict = self.grades.pop(0) if self.grades else STRONG
            if isinstance(verdict, Exception):
                raise verdict
            self.calls.append(("grade", messages))
            return Reply([], json.dumps(verdict), [], usage)
        if schema is prompts.ROUTE_SCHEMA:
            self.calls.append(("route", messages))
            return Reply([], json.dumps({"route": self.route, "reason": "r"}), [], usage)
        self.calls.append(("main", list(messages), allow_tools))
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        if isinstance(step, list) and allow_tools:
            calls = [ToolCall(f"t{len(self.calls)}_{i}", n, a) for i, (n, a) in enumerate(step)]
            return Reply(
                [{"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in calls], "", calls, usage
            )
        assert not isinstance(step, list), "the script wanted a tool call when tools were switched off"
        return Reply([{"type": "text", "text": step}], step, [], usage)

    def main(self):
        return [c for c in self.calls if c[0] == "main"]


STRONG = {"verdict": "strong", "search": 0, "reason": "", "query": ""}


def weak(query, n=1):
    return {"verdict": "weak", "search": n, "reason": "off topic", "query": query}


def say(
    text="It reaches 92.5% [1].",
    evidence="E1",
    quote="reaches 92.5% accuracy on deep memory retrieval",
    status="answered",
):
    cites = [{"n": 1, "evidence_id": evidence, "quote": quote}] if quote else []
    return json.dumps({"status": status, "answer": text, "citations": cites})


NOTHING = say("The papers do not say.", status="not_found", quote="")


def search(q):
    return ("search_index", {"query": q})


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, data_dir=tmp_path / "data", runs_dir=tmp_path / "runs", top_k=2)


@pytest.fixture
def box(settings):
    index = PaperIndex(QdrantClient(":memory:"), HashEmbedder())
    index.add(MEMGPT)
    index.add(ZEP)
    return Toolbox(settings, index, FakeLibrary(), FakeArxiv(), [MEMGPT.meta, ZEP.meta])


@pytest.fixture
def ask(settings, box):
    def run(llm, question="How accurate is MemGPT with GPT-4 on deep memory retrieval?", mode="agent", on_step=None):
        assistant = Assistant(settings, box=box, llm=llm)
        return assistant.ask(question, mode, on_step)

    return run


@pytest.fixture
def client(settings, box):
    def make(llm=None, **changes):
        for k, v in changes.items():
            setattr(settings, k, v)
        c = TestClient(
            create_app(settings, Assistant(settings, box=box, llm=llm or ScriptedLLM(say()))),
            base_url="https://testserver",
        )
        c.__enter__()
        return c

    return make
