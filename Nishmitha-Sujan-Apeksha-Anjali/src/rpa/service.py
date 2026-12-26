"""Wires everything together. The CLI, the API, and the evaluation all go through Assistant.ask."""

from collections.abc import Callable
from functools import cached_property
from typing import Literal, get_args

from . import agent, baseline, local, prompts, router
from .arxiv import ArxivClient
from .config import Settings
from .embed import FastEmbedder
from .index import PaperIndex, connect
from .library import Library, load_manifest
from .llm import LLM, connect_model
from .models import Result
from .parsing import DoclingParser
from .tools import Toolbox
from .trace import Step, Trace

Mode = Literal["auto", "rag", "agent"]
MAX_QUESTION = 2000


def open_library(settings: Settings) -> Library:
    arxiv = ArxivClient(
        settings.data_dir / "arxiv_cache",
        min_interval=settings.arxiv_min_interval_s,
        cache_hours=settings.arxiv_cache_hours,
        max_pdf_mb=settings.max_pdf_mb,
    )
    parser = DoclingParser(settings.docling_artifacts, settings.max_pdf_pages)
    return Library(settings.data_dir, arxiv, parser, plain=settings.plain_pdf)


def open_index(settings: Settings) -> PaperIndex:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    client = connect(
        settings.qdrant_url,
        settings.qdrant_api_key,
        str(settings.data_dir / ("qdrant-plain-v2" if settings.plain_pdf else "qdrant")),
    )
    index = PaperIndex(client, FastEmbedder(settings.embed_model, settings.data_dir / "models"))
    if settings.plain_pdf:
        index.collection += "_plain_v2"
    return index


class Assistant:
    def __init__(self, settings: Settings, *, box: Toolbox | None = None, llm: LLM | None = None):
        self.settings = settings
        self.owner = ""
        if box is None:
            library = open_library(settings)
            box = Toolbox(settings, open_index(settings), library, library.arxiv, load_manifest(settings.corpus_file))
        self.box = box
        key = settings.groq_key if settings.model.startswith("groq/") else settings.gemini_key
        self.llm: LLM = llm or connect_model(
            settings.model, max_tokens=settings.max_output_tokens, timeout_s=settings.llm_timeout_s, key=key or None
        )

    @cached_property
    def agent_prompt(self) -> str:
        """Built once: it must be identical on every call for the prompt cache to work."""
        return prompts.agent(list(self.box.papers.values()), self.box.library, self.settings.max_tool_calls)

    def ask(
        self,
        question: str,
        mode: Mode = "auto",
        on_step: Callable[[Step], None] | None = None,
        on_start: Callable[[Step], None] | None = None,
    ) -> Result:
        """`on_start` and `on_step` see each step begin and end. An exception raised by either ends the run."""
        question = question.strip()
        if not question:
            raise ValueError("the question is empty")
        if len(question) > MAX_QUESTION:
            raise ValueError(f"the question is longer than {MAX_QUESTION} characters")
        if mode not in get_args(Mode):
            raise ValueError(f"unknown mode: {mode}")
        self.box.index.require()
        runs, model = self.settings.runs_dir, "local" if self.settings.local_only else self.settings.model
        with Trace(question, mode, runs, model=model, on_step=on_step, on_start=on_start) as trace:
            used, why = str(mode), ""
            trace.record.owner = self.owner
            if self.settings.local_only:
                used = "local"
                answer = local.answer(question, self.box, trace)
            elif mode == "rag":
                answer = baseline.answer(question, self.box, self.llm, trace)
            elif mode == "agent":
                answer = agent.answer(question, self.box, self.llm, trace, self.agent_prompt)
            else:
                answer, used, why = router.answer(question, self.box, self.llm, trace, self.agent_prompt)
            result = Result(
                run_id=trace.run_id,
                question=question,
                mode=used,
                answer=answer,
                route=why,
                tool_calls=trace.tool_calls,
                seconds=round(trace.worked, 2),
                usage=trace.usage,
            )
            trace.record.result = result
        return result
