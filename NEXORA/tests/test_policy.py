"""Tests for local Markdown knowledge base policy retrieval."""

from __future__ import annotations

from policy.retriever import PolicyRetriever


def test_retriever_loads_local_kb_documents() -> None:
    retriever = PolicyRetriever()
    docs = retriever.list_documents()
    assert "refund_policy.md" in docs
    assert "shipping_returns.md" in docs
    assert "warranty_support.md" in docs
    assert retriever.chunk_count >= 10


def test_electronics_window_query_returns_time_windows_section() -> None:
    retriever = PolicyRetriever()
    hits = retriever.search("electronics refund window 15 days", top_k=3)
    assert len(hits) >= 1
    assert any("15 days" in h.content for h in hits)
    assert hits[0].source_file == "refund_policy.md"


def test_gift_card_query_finds_non_refundable_policy() -> None:
    retriever = PolicyRetriever()
    hits = retriever.search("Are digital gift cards refundable?", top_k=3)
    assert any("Gift Cards" in h.content or "non-refundable" in h.content.lower() for h in hits)


def test_empty_query_returns_empty_list() -> None:
    retriever = PolicyRetriever()
    assert retriever.search("   ") == []
