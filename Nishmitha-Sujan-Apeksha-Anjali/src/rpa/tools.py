"""The three tools. All are read-only."""

from dataclasses import dataclass, field
from typing import Any

from .answer import Evidence, render
from .arxiv import ArxivClient, ArxivUnavailable, PaperNotAvailable, find_ids
from .config import Settings
from .index import PaperIndex
from .library import Library, find_section, outline, section_chunks
from .models import Chunk, PaperMeta, Passage, Source
from .parsing import ParseError

SEARCHES = ("search_index", "search_arxiv")


def _tool(name: str, description: str, **params: str) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {k: {"type": "string", "description": v} for k, v in params.items()},
            "required": list(params),
            "additionalProperties": False,
        },
    }


TOOLS = [
    _tool(
        "search_index",
        "Search the text of the indexed papers and get the best-matching passages, from any of them. Use it for a "
        "specific fact, or to find out which paper covers something. Search for one thing at a time: to compare two "
        "papers, name one paper in each query.",
        query="What to look for, in the words a paper would use. Name the paper if you know it.",
    ),
    _tool(
        "read_section",
        "Read one section of one paper in full, with its subsections and tables. Use it when you know where the "
        "answer is, and for questions about how a paper does something, which single passages rarely cover. Works "
        "for indexed papers and for papers search_arxiv has returned; the first read of a new paper takes about a "
        "minute.",
        paper_id="The arXiv ID, such as 2310.08560.",
        section="A section number or name, such as 3.1 or Evaluation.",
    ),
    _tool(
        "search_arxiv",
        "Search arXiv for papers that are not in the index. Use it when the question is about a paper or a "
        "development the index does not have. Returns titles and abstracts; use read_section for anything the "
        "abstract does not say.",
        query="A few keywords or a paper title. Every word must match, so leave out filler words.",
    ),
]


@dataclass
class ToolOutput:
    text: str
    passages: list[Passage] = field(default_factory=list)
    is_error: bool = False

    def summary(self) -> dict[str, Any]:
        """What the trace records; the full passages are stored once, under the run's evidence."""
        found = [
            {"id": p.evidence_id, "paper": p.chunk.paper_id, "section": p.chunk.section, "page": p.chunk.page}
            | ({"title": p.chunk.title} if p.source == "arxiv" else {})
            for p in self.passages
        ]
        return {"passages": found} if found else {"message": self.text[:500]}


class Toolbox:
    """What the tools need, shared by all questions."""

    def __init__(
        self, settings: Settings, index: PaperIndex, library: Library, arxiv: ArxivClient, papers: list[PaperMeta]
    ):
        self.settings, self.index, self.library, self.arxiv = settings, index, library, arxiv
        self.papers = {p.paper_id: p for p in papers}

    def session(self, question: str) -> "ToolSession":
        return ToolSession(self, question)


class ToolSession:
    """The tools as one question sees them, with the evidence gathered so far.

    A paper outside the index can be opened only if this session's arXiv search returned it or the question
    names its ID. Text inside a paper therefore cannot make the assistant fetch anything.
    """

    def __init__(self, box: Toolbox, question: str):
        self.box = box
        self.evidence = Evidence()
        self._named = set(find_ids(question))
        self._found: dict[str, PaperMeta] = {}

    def run(self, name: str, args: dict[str, Any]) -> ToolOutput:
        wanted = {"search_index": ("query",), "search_arxiv": ("query",), "read_section": ("paper_id", "section")}
        if name not in wanted:
            return _error(f"There is no tool called {name}.")
        values = [args.get(k) for k in wanted[name]]
        if not all(isinstance(v, str) and v.strip() for v in values):
            return _error(f"{name} needs text for: {', '.join(wanted[name])}.")
        return getattr(self, name)(*(str(v).strip()[:500] for v in values))

    def search_index(self, query: str) -> ToolOutput:
        s = self.box.settings
        return self._show(self.box.index.search(query, s.top_k, s.retrieval_mode), "index", "No passages matched.")

    def search_arxiv(self, query: str) -> ToolOutput:
        try:
            papers = self.box.arxiv.search(query, self.box.settings.arxiv_results)
        except ArxivUnavailable as e:
            return _error(
                f"arXiv search is not available right now: {e}. Work with the indexed papers, and tell the "
                "reader that new papers could not be checked."
            )
        chunks = []
        for p in papers:
            self._found[p.paper_id] = p
            heading = f"{p.title}. {', '.join(p.authors[:6])}{' et al.' if len(p.authors) > 6 else ''}. {p.published}."
            chunks.append(
                Chunk(
                    chunk_id=f"arxiv:{p.paper_id}",
                    paper_id=p.paper_id,
                    title=p.title,
                    section="arXiv listing",
                    page=0,
                    kind="abstract",
                    text=f"{heading}\n{p.abstract}",
                )
            )
        return self._show(chunks, "arxiv", "arXiv has no paper matching all of these words. Try fewer or other words.")

    def read_section(self, paper_id: str, section: str) -> ToolOutput:
        meta = self._resolve(paper_id)
        if meta is None:
            return _error(
                f"{paper_id} is not an indexed paper and has not come up in search_arxiv. Find it with "
                "search_arxiv first."
            )
        try:
            paper = self.box.library.get(meta)
        except (PaperNotAvailable, ParseError, ArxivUnavailable) as e:
            return _error(f"The full text of {meta.paper_id} could not be read: {e}. Its abstract may still help.")

        names = "Sections of this paper: " + "; ".join(outline(paper))
        found = find_section(paper, section)
        chunks = section_chunks(paper, found) if found else []
        if not chunks:
            return _error(f"{meta.label} has no section matching {section!r}. {names}")
        shown: list[Chunk] = []
        size = 0
        for c in chunks:
            if shown and size + len(c.text) > self.box.settings.max_section_chars:
                break
            shown.append(c)
            size += len(c.text)
        out = self._show(shown, "section", "")
        if len(shown) < len(chunks):
            rest = list(dict.fromkeys(c.section.split(" > ")[-1] for c in chunks[len(shown) :]))
            out.text += f"\nThis section is long and stops here. Not shown: {'; '.join(rest)}."
        if meta.paper_id not in self.box.papers:
            out.text += f"\n{names}"
        return out

    def _resolve(self, paper_id: str) -> PaperMeta | None:
        ids = find_ids(paper_id)
        if not ids:  # the model wrote a name instead of an ID
            return next((p for p in self.box.papers.values() if p.short.lower() == paper_id.lower()), None)
        pid = ids[0]
        if known := self.box.papers.get(pid) or self._found.get(pid):
            return known
        if pid not in self._named:
            return None
        try:
            hits = [p for p in self.box.arxiv.search(pid, 1) if p.paper_id == pid]
        except ArxivUnavailable:
            hits = []
        self._found[pid] = hits[0] if hits else PaperMeta(paper_id=pid, title=f"arXiv:{pid}")
        return self._found[pid]

    def _show(self, chunks: list[Chunk], source: Source, nothing: str) -> ToolOutput:
        passages = [self.evidence.add(c, source) for c in chunks]
        return ToolOutput(render(passages) if passages else nothing, passages)


def _error(message: str) -> ToolOutput:
    return ToolOutput(message, is_error=True)
