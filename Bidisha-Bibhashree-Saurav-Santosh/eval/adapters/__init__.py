"""Retrieval approaches under comparison."""
from .base import Adapter
from .full_history import FullHistoryAdapter
from .mem0_adapter import Mem0Adapter
from .recall_memory import RecallAdapter
from .vector_retrieval import VectorRetrievalAdapter

ADAPTERS: dict[str, type[Adapter]] = {
    a.name: a for a in (FullHistoryAdapter, VectorRetrievalAdapter, RecallAdapter, Mem0Adapter)}
