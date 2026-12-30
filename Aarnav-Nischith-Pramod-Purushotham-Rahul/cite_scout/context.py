"""Everything a system needs to answer one question."""
from __future__ import annotations

from .arxiv_client import ArxivClient, ArxivError
from .chunking import chunk_paper
from .config import Settings
from .graph import CitationGraph
from .guardrails import is_refusal
from .index import Retriever, make_embedder
from .library import load_library, load_parsed, parse_cached
from .llm import LLM, LLMResponse
from .models import Answer, Chunk, Evidence, Paper, ParsedPaper, Section, Trace, citation_numbers
from .prompts import ANSWER


class Context:
    def __init__(self, settings: Settings, llm: LLM, retriever: Retriever, arxiv: ArxivClient,
                 papers: list[Paper], graph: CitationGraph | None) -> None:
        self.s, self.llm, self.retriever, self.arxiv = settings, llm, retriever, arxiv
        self.papers, self.graph = papers, graph
        self.trace = Trace()
        self.fetched: dict[str, ParsedPaper] = {}

    @classmethod
    def open(cls, s: Settings) -> "Context":
        papers = load_library(s)
        graph = CitationGraph.load(papers, s.graph_path) if s.graph_path.exists() else None
        return cls(s, LLM(s), Retriever.from_settings(s, make_embedder(s)), ArxivClient(s), papers, graph)

    def start(self) -> None:
        """Forget the last question, including papers fetched for it."""
        self.trace = Trace()
        self.fetched = {}
        self.retriever.reset()
        self.arxiv.network_seconds = 0.0

    # -- model ------------------------------------------------------------
    def chat(self, step: str, messages: list[dict], **kw) -> LLMResponse:
        r = self.llm.chat(messages, **kw)
        self.trace.prompt_tokens += r.prompt_tokens
        self.trace.completion_tokens += r.completion_tokens
        self.trace.add(step, kind="llm", output=r.text, seconds=round(r.seconds, 2),
                       tool_calls=[{"name": c.name, "arguments": c.arguments} for c in r.tool_calls],
                       prompt_tokens=r.prompt_tokens, completion_tokens=r.completion_tokens)
        return r

    def write_answer(self, question: str, evidence: list[Evidence], note: str = "") -> Answer:
        """One cited answer from numbered evidence. Shared, so every system uses one prompt."""
        if not evidence:
            return Answer("NOT_FOUND: nothing relevant was retrieved.", [], refused=True)
        reply = self.chat("answer", [
            {"role": "system", "content": ANSWER},
            {"role": "user", "content": f"Evidence:\n{format_evidence(evidence)}\n\n"
                                        f"Question: {question}{note}"}])
        return finish(reply.text, evidence)

    # -- retrieval --------------------------------------------------------
    def search(self, query: str, k: int, **kw) -> list[Chunk]:
        chunks = self.retriever.search(query, k, **kw)
        self.trace.add("search", query=query, **kw,
                       results=[{"id": c.chunk_id, "section": c.section} for c in chunks])
        return chunks

    def arxiv_search(self, query: str, k: int = 5) -> list[Paper]:
        try:
            found = self.arxiv.search(query, k)
        except ArxivError as e:
            self.trace.add("arxiv_search", query=query, error=str(e))
            return []
        self.trace.add("arxiv_search", query=query, results=[f"{p.paper_id} {p.title}" for p in found])
        return found

    def fetch_paper(self, paper: Paper) -> None:
        """Ingest one new paper for this question only. Falls back to its abstract."""
        try:
            doc = parse_cached(self.s, self.arxiv, paper)
        except (ArxivError, ValueError, RuntimeError) as e:
            self.trace.add("fetch_failed", paper=paper.paper_id, error=str(e))
            doc = ParsedPaper(paper.paper_id, paper.title, paper.year, "abstract", [])
        if paper.abstract:  # the API's abstract is cleaner than the parsed one
            doc.sections = [Section("Abstract", paper.abstract),
                            *(s for s in doc.sections if s.title.lower() != "abstract")]
        chunks = chunk_paper(doc, self.s.chunk_words, self.s.chunk_overlap)
        if chunks:
            self.retriever.add_temporary(chunks)
        self.fetched[paper.paper_id] = doc
        self.trace.add("fetch_paper", paper=paper.paper_id, title=paper.title, chunks=len(chunks))

    def document(self, paper_id: str) -> ParsedPaper | None:
        """A library paper or one fetched for this question. Files cached by an earlier
        question do not count, or results would depend on the order of questions."""
        if paper_id in self.fetched:
            return self.fetched[paper_id]
        in_library = any(p.paper_id == paper_id for p in self.papers)
        return load_parsed(self.s, paper_id) if in_library else None


def number_chunks(chunks: list[Chunk]) -> list[Evidence]:
    return [Evidence(i, c.paper_id, c.title, c.section, c.text) for i, c in enumerate(chunks, 1)]


def format_evidence(evidence: list[Evidence]) -> str:
    return "\n\n".join(f"[{e.n}] {e.title} ({e.paper_id}), section: {e.section}\n{e.text}" for e in evidence)


def finish(text: str, evidence: list[Evidence]) -> Answer:
    valid = {e.n for e in evidence}
    return Answer(text.strip(), evidence, refused=is_refusal(text),
                  invalid_citations=sorted(set(citation_numbers(text)) - valid))
