"""Local Markdown knowledge base retriever (zero external ML dependencies).

Uses section-based chunking and TF-IDF-weighted token scoring so policy
retrieval works reliably offline and during demos.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

from config.settings import get_settings

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "to", "of", "in", "for", "on", "with", "at", "by", "from", "as", "into",
    "about", "can", "could", "should", "would", "will", "do", "does", "did",
    "i", "my", "me", "we", "our", "you", "your", "it", "its", "this", "that",
    "and", "or", "but", "if", "not", "no", "what", "when", "how", "why", "who",
    "please", "help", "tell", "know", "want", "need", "get", "have", "has",
}

SYNONYM_MAP = {
    "return": ["refund", "returns"],
    "returns": ["refund", "return"],
    "money": ["refund"],
    "back": ["refund"],
    "damaged": ["defective", "broken", "warranty"],
    "broken": ["defective", "damaged", "warranty"],
    "cancel": ["cancellation", "cancelled"],
    "cancellation": ["cancel", "cancelled"],
    "gift": ["gift_card", "non-refundable", "digital"],
    "days": ["window", "timeframe", "timeframes"],
    "time": ["window", "timeframe", "days"],
    "deadline": ["window", "days"],
    "twice": ["duplicate"],
    "again": ["duplicate"],
    "multiple": ["duplicate"],
    "approve": ["approval", "admin"],
    "approval": ["approve", "admin", "human"],
    "track": ["tracking", "shipped", "shipping"],
    "late": ["delayed", "lost"],
}


@dataclass(frozen=True)
class PolicyChunk:
    """A single heading-scoped section from a knowledge base document."""

    source_file: str
    section_title: str
    section_anchor: str
    content: str
    score: float = 0.0

    @property
    def citation(self) -> str:
        return f"{self.source_file}#{self.section_anchor}"

    def to_dict(self) -> dict[str, object]:
        return {
            "source_file": self.source_file,
            "section_title": self.section_title,
            "citation": self.citation,
            "content": self.content,
            "score": round(self.score, 4),
        }


def _tokenize(text: str) -> list[str]:
    raw_tokens = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)?", text.lower())
    return [tok for tok in raw_tokens if len(tok) > 1 and tok not in STOPWORDS]


def _slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9\s-]", "", title.lower()).strip()
    return re.sub(r"\s+", "-", slug)


def _expand_query_tokens(tokens: list[str]) -> list[str]:
    expanded = list(tokens)
    for tok in tokens:
        expanded.extend(SYNONYM_MAP.get(tok, []))
    return expanded


class PolicyRetriever:
    """Indexes local Markdown files and returns top relevant policy sections."""

    def __init__(self, kb_dir: Path | None = None) -> None:
        self.kb_dir = kb_dir or get_settings().knowledge_base_dir
        self._chunks: list[PolicyChunk] = []
        self._idf: dict[str, float] = {}
        self._chunk_tf: list[dict[str, float]] = []
        self.reload()

    def reload(self) -> None:
        """Read and index all Markdown files in the knowledge base directory."""
        chunks: list[PolicyChunk] = []
        if self.kb_dir.exists():
            for md_file in sorted(self.kb_dir.glob("*.md")):
                text = md_file.read_text(encoding="utf-8")
                chunks.extend(self._split_markdown(md_file.name, text))

        self._chunks = chunks
        doc_freq: dict[str, int] = {}
        chunk_tfs: list[dict[str, float]] = []

        for chunk in chunks:
            tokens = _tokenize(f"{chunk.section_title} {chunk.section_title} {chunk.content}")
            tf: dict[str, float] = {}
            total = max(len(tokens), 1)
            for tok in tokens:
                tf[tok] = tf.get(tok, 0.0) + 1.0
            for tok in tf:
                tf[tok] = tf[tok] / total
                doc_freq[tok] = doc_freq.get(tok, 0) + 1
            chunk_tfs.append(tf)

        n_docs = max(len(chunks), 1)
        self._idf = {
            tok: math.log((n_docs + 1) / (df + 1)) + 1.0
            for tok, df in doc_freq.items()
        }
        self._chunk_tf = chunk_tfs

    @staticmethod
    def _split_markdown(filename: str, markdown_text: str) -> list[PolicyChunk]:
        chunks: list[PolicyChunk] = []
        current_title = filename.replace(".md", "").replace("_", " ").title()
        current_lines: list[str] = []

        def flush() -> None:
            body = "\n".join(current_lines).strip()
            if body:
                chunks.append(
                    PolicyChunk(
                        source_file=filename,
                        section_title=current_title,
                        section_anchor=_slugify(current_title),
                        content=body,
                    )
                )

        for line in markdown_text.splitlines():
            if line.startswith("## "):
                flush()
                current_title = line[3:].strip()
                current_lines = []
            elif line.startswith("# ") and not current_lines:
                current_title = line[2:].strip()
            else:
                current_lines.append(line)
        flush()
        return chunks

    @property
    def chunk_count(self) -> int:
        return len(self._chunks)

    def list_documents(self) -> list[str]:
        return sorted({chunk.source_file for chunk in self._chunks})

    def search(self, query: str, top_k: int = 3) -> list[PolicyChunk]:
        """Return up to ``top_k`` policy sections ranked by TF-IDF relevance."""
        cleaned = (query or "").strip()
        if not cleaned or not self._chunks:
            return []

        base_tokens = _tokenize(cleaned)
        if not base_tokens:
            return []

        query_tokens = _expand_query_tokens(base_tokens)
        scored: list[PolicyChunk] = []

        for chunk, tf in zip(self._chunks, self._chunk_tf):
            score = 0.0
            title_lower = chunk.section_title.lower()
            for idx, tok in enumerate(query_tokens):
                # Original query tokens weigh more than expanded synonyms
                weight = 1.0 if idx < len(base_tokens) else 0.55
                if tok in tf:
                    score += weight * tf[tok] * self._idf.get(tok, 1.0)
                if tok in title_lower:
                    score += weight * 0.25
            if score > 0:
                scored.append(
                    PolicyChunk(
                        source_file=chunk.source_file,
                        section_title=chunk.section_title,
                        section_anchor=chunk.section_anchor,
                        content=chunk.content,
                        score=score,
                    )
                )

        scored.sort(key=lambda c: c.score, reverse=True)
        return scored[: max(1, top_k)]
