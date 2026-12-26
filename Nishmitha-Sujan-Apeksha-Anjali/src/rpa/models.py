"""Types shared across the package."""

from typing import Literal

from pydantic import BaseModel, Field


class PaperMeta(BaseModel):
    paper_id: str  # arXiv ID without version, e.g. "2310.08560"
    title: str
    short: str = ""  # the name people use, e.g. "MemGPT"
    authors: list[str] = []
    published: str = ""
    abstract: str = ""

    @property
    def label(self) -> str:
        return f"{self.short} — {self.title}" if self.short else self.title

    @property
    def url(self) -> str:
        return f"https://arxiv.org/abs/{self.paper_id}"


class Chunk(BaseModel):
    """A piece of one section of one paper."""

    chunk_id: str
    paper_id: str
    title: str
    section: str  # full path, e.g. "3 Experiments > 3.1 Setup"
    page: int
    kind: Literal["text", "table", "abstract"] = "text"
    text: str
    order: int = 0
    searchable: bool = True


Source = Literal["index", "section", "arxiv"]


class Passage(BaseModel):
    """A chunk the model has been shown in this run, under a short ID it can cite."""

    evidence_id: str
    chunk: Chunk
    source: Source


class Section(BaseModel):
    number: str = ""  # "3.1", "A.2", or "" when unnumbered
    name: str
    path: str
    depth: int
    page: int
    chunk_ids: list[str] = []  # this section only, not its children


class ParsedPaper(BaseModel):
    meta: PaperMeta
    pages: int
    sections: list[Section]
    chunks: list[Chunk]


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    waited_s: float = 0.0  # lost to the model provider's rate limits and outages

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens + self.cache_read_tokens + self.cache_write_tokens

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(**{f: getattr(self, f) + getattr(other, f) for f in Usage.model_fields})


Status = Literal["answered", "partial", "not_found", "unsupported"]


class Citation(BaseModel):
    n: int
    evidence_id: str
    quote: str
    verified: bool = False  # the quote is in the passage word for word
    warning: str = ""  # why a verified quote may still mislead
    paper_id: str = ""
    title: str = ""
    section: str = ""
    page: int = 0
    url: str = ""


class Answer(BaseModel):
    status: Status
    text: str
    citations: list[Citation] = []


class Result(BaseModel):
    """What a caller gets back for one question."""

    run_id: str
    question: str
    mode: str  # which answerer produced the answer: rag, agent, closed_book
    answer: Answer
    tool_calls: int = 0
    seconds: float = 0.0
    usage: Usage = Field(default_factory=Usage)
    route: str = ""  # why this answerer was chosen, when the router chose it
