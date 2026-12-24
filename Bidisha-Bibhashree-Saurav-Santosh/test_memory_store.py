"""
Storage tests. Run:  python -m pytest test_memory_store.py -v

Offline tests use a fake embedder and temporary folders, so they need no API key
and never touch real data. The one live test runs only if GEMINI_API_KEY is set.
"""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from qdrant_client import QdrantClient, models

import memory_store as ms

DIM = 64


class FakeEmbedder:
    """Deterministic bag-of-words vectors. Not semantic; for logic tests only."""
    model = "fake"
    dimension = DIM

    def __call__(self, text, is_query=False):
        vector = [0.0] * DIM
        for word in text.lower().replace(".", "").split():
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % DIM] += 1.0
        return vector


@pytest.fixture
def store(tmp_path):
    s = ms.MemoryStore(path=tmp_path, collection="test", embedder=FakeEmbedder())
    yield s
    s.close()


def test_initialization(store):
    vectors = store.client.get_collection("test").config.params.vectors
    assert vectors.size == DIM and vectors.distance == models.Distance.COSINE


def test_reopen_keeps_data(tmp_path):
    a = ms.MemoryStore(path=tmp_path, collection="test", embedder=FakeEmbedder())
    a.add_memory("alice", "likes diagrams")
    a.close()
    b = ms.MemoryStore(path=tmp_path, collection="test", embedder=FakeEmbedder())
    assert len(b.list_memories("alice")) == 1
    b.close()


def test_persists_across_processes(tmp_path):
    code = (
        "import sys, memory_store as ms\n"
        "from test_memory_store import FakeEmbedder\n"
        "s = ms.MemoryStore(path=sys.argv[1], collection='test', embedder=FakeEmbedder())\n"
        "s.add_memory('alice', 'studies graphs')\n"
        "s.close()\n"
    )
    subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)],
        check=True, cwd=Path(__file__).parent,
    )
    s = ms.MemoryStore(path=tmp_path, collection="test", embedder=FakeEmbedder())
    assert [m["fact"] for m in s.list_memories("alice")] == ["studies graphs"]
    s.close()


def test_store_and_fields(store):
    m = store.add_memory(
        "alice",
        {"fact": "Finds recursion hard.", "topic": "Python", "confidence": 3},
        metadata={"session": 1},
    )
    assert m["id"] and m["user_id"] == "alice" and m["confidence"] == 1.0
    assert m["created_at"] == m["last_updated"]
    assert m["metadata"] == {"session": 1}
    assert store.get_memory("alice", m["id"]) == m
    json.dumps(m)  # memory_engine serialises records into prompts


def test_duplicates_are_not_stored_twice(store):
    a = store.add_memory("alice", "Finds recursion hard.")
    b = store.add_memory("alice", "  finds   RECURSION hard ")
    c = store.add_memory("bob", "Finds recursion hard.")
    assert a["id"] == b["id"] != c["id"]
    assert len(store.list_memories("alice")) == 1


def test_search_ranking_top_k_and_empty(store):
    assert store.search_memories("alice", "anything") == []
    store.add_memories("alice", [
        {"fact": "recursion is difficult"},
        {"fact": "enjoys cricket matches"},
        {"fact": "prefers visual diagrams"},
    ])
    results = store.search_memories("alice", "recursion difficult", top_k=2)
    assert len(results) == 2
    assert results[0]["fact"] == "recursion is difficult"
    assert results[0]["score"] >= results[1]["score"]
    assert store.search_memories("alice", "   ") == []


def test_user_isolation(store):
    secret = store.add_memory("alice", "alice private recursion note")
    store.add_memory("bob", "bob likes loops")

    hits = store.search_memories("bob", "alice private recursion note", top_k=10)
    assert [h["user_id"] for h in hits] == ["bob"]
    assert [m["user_id"] for m in store.list_memories("bob")] == ["bob"]
    for attack in (
        lambda: store.get_memory("bob", secret["id"]),
        lambda: store.update_memory("bob", secret["id"], "hacked"),
        lambda: store.delete_memory("bob", secret["id"]),
    ):
        with pytest.raises(ms.MemoryNotFoundError):
            attack()
    assert store.get_memory("alice", secret["id"]) == secret


def test_update(store):
    m = store.add_memory("alice", "finds recursion hard", metadata={"keep": True})
    new = store.update_memory(
        "alice", m["id"],
        {"fact": "understands recursion", "user_id": "bob", "id": "x", "created_at": "x"},
        metadata={"extra": 2},
    )
    assert new["id"] == m["id"] and new["user_id"] == "alice"
    assert new["created_at"] == m["created_at"]
    assert new["last_updated"] > m["last_updated"]
    assert new["metadata"] == {"keep": True, "extra": 2}
    assert store.search_memories("alice", "understands recursion")[0]["score"] > 0.99

    status_only = store.update_memory("alice", m["id"], {"status": "resolved"})
    assert status_only["fact"] == "understands recursion"

    other = store.add_memory("alice", "likes loops")
    with pytest.raises(ms.DuplicateMemoryError):
        store.update_memory("alice", other["id"], "Understands recursion.")


def test_delete_one(store):
    a = store.add_memory("alice", "fact one")
    store.add_memory("alice", "fact two")
    assert store.delete_memory("alice", a["id"])
    assert [m["fact"] for m in store.list_memories("alice")] == ["fact two"]
    assert a["id"] not in [h["id"] for h in store.search_memories("alice", "fact one")]
    with pytest.raises(ms.MemoryNotFoundError):
        store.delete_memory("alice", a["id"])


def test_delete_all_for_one_user(store):
    store.add_memories("alice", [{"fact": "one"}, {"fact": "two"}])
    store.add_memory("bob", "three")
    assert store.delete_user_memories("alice") == 2
    assert store.list_memories("alice") == []
    assert store.search_memories("alice", "one") == []
    assert len(store.list_memories("bob")) == 1
    assert store.delete_user_memories("alice") == 0


@pytest.mark.parametrize("bad", ["", "   ", None, 5, "a b", "x" * 129])
def test_invalid_user_id(store, bad):
    for call in (
        lambda: store.add_memory(bad, "fact"),
        lambda: store.search_memories(bad, "q"),
        lambda: store.list_memories(bad),
        lambda: store.delete_user_memories(bad),
    ):
        with pytest.raises(ms.InvalidInputError):
            call()


def test_invalid_input(store):
    for bad in ("", "   ", {}, {"fact": None}, 42):
        with pytest.raises(ms.InvalidInputError):
            store.add_memory("alice", bad)
    with pytest.raises(ms.InvalidInputError):
        store.search_memories("alice", "q", top_k=0)
    with pytest.raises(ms.MemoryNotFoundError):
        store.get_memory("alice", "not-a-uuid")


def test_embedding_failures_store_nothing(store):
    def boom(text, is_query=False):
        raise RuntimeError("network down")

    for embedder in (boom, lambda t, q=False: [1.0] * 3, lambda t, q=False: [0.0] * DIM):
        store.embedder = embedder
        with pytest.raises(ms.EmbeddingError):
            store.add_memory("alice", "fact")
    assert store.list_memories("alice") == []


def test_mismatched_collection_is_left_alone(tmp_path):
    client = QdrantClient(path=str(tmp_path))
    client.create_collection(
        "test", vectors_config=models.VectorParams(size=3, distance=models.Distance.COSINE)
    )
    client.close()
    with pytest.raises(ms.DatabaseError):
        ms.MemoryStore(path=tmp_path, collection="test", embedder=FakeEmbedder())
    client = QdrantClient(path=str(tmp_path))
    assert client.get_collection("test").config.params.vectors.size == 3
    client.close()


def test_changed_embedding_model_is_rejected(tmp_path):
    a = ms.MemoryStore(path=tmp_path, collection="test", embedder=FakeEmbedder())
    a.add_memory("alice", "fact")
    a.close()
    other = FakeEmbedder()
    other.model = "different"
    with pytest.raises(ms.DatabaseError):
        ms.MemoryStore(path=tmp_path, collection="test", embedder=other)


def test_second_client_gives_clear_error(store, tmp_path):
    with pytest.raises(ms.DatabaseError, match="one process"):
        ms.MemoryStore(path=tmp_path, collection="test", embedder=FakeEmbedder())


@pytest.mark.parametrize("model", ["gemini-embedding-2", "gemini-embedding-001"])
def test_gemini_request_format(model):
    sent = []

    def embed_content(**kwargs):
        sent.append(kwargs)
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[1.0, 2.0])])

    embedder = ms.GeminiEmbedder(model=model, dimension=2)
    embedder._client = SimpleNamespace(models=SimpleNamespace(embed_content=embed_content))
    assert embedder("hi", is_query=True) == [1.0, 2.0]
    if model.endswith("001"):
        assert sent[0]["contents"] == "hi"
        assert sent[0]["config"].task_type == "RETRIEVAL_QUERY"
    else:
        assert sent[0]["contents"] == "task: search result | query: hi"
        assert sent[0]["config"].task_type is None
    assert sent[0]["config"].output_dimensionality == 2


def test_missing_api_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ms.EmbeddingError, match="GEMINI_API_KEY"):
        ms.GeminiEmbedder()("hi")


def test_records_work_with_memory_engine(store, monkeypatch):
    """Real memory_engine functions, fake Gemini replies."""
    import memory_engine

    record = store.add_memory("alice", "finds recursion hard")

    def reply(data):
        response = SimpleNamespace(text=json.dumps(data))
        client = SimpleNamespace(
            models=SimpleNamespace(generate_content=lambda **kw: response)
        )
        monkeypatch.setattr(memory_engine, "get_ai_client", lambda: client)

    reply([record])
    found = memory_engine.retrieve_relevant_memories("recursion", store.list_memories("alice"))
    assert found[0]["id"] == record["id"]

    reply({"fact": "understands recursion", "topic": "Python", "status": "active",
           "confidence": 1.0, "source": "conversation"})
    merged = memory_engine.resolve_memory_update(record, {"fact": "understands recursion"})
    assert store.update_memory("alice", record["id"], merged)["fact"] == "understands recursion"


@pytest.mark.skipif(not os.getenv("GEMINI_API_KEY"), reason="GEMINI_API_KEY not set")
def test_live_semantic_retrieval(tmp_path):
    s = ms.MemoryStore(path=tmp_path, collection="live")
    s.add_memories("alice", [
        {"fact": "The student finds recursion difficult."},
        {"fact": "The student's favourite food is biryani."},
    ])
    top = s.search_memories("alice", "functions that call themselves", top_k=1)
    assert "recursion" in top[0]["fact"]
    s.close()
