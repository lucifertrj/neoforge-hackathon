"""
Recall's long-term memory database (Qdrant Local Mode + Gemini embeddings).

Quick use:

    from memory_store import get_memory_store

    store = get_memory_store()
    store.add_memory("student_1", {"fact": "Finds recursion hard.", "topic": "Python"})
    store.search_memories("student_1", "recursion practice", top_k=5)

Every read, update and delete is restricted to the user_id you pass in.
The caller must take user_id from a trusted login/session, never from chat text.
"""

import atexit
import hashlib
import math
import os
import re
import threading
import uuid
import warnings
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from qdrant_client import QdrantClient, models

ROOT_DIR = Path(__file__).resolve().parent
load_dotenv(ROOT_DIR / ".env")

DEFAULT_PATH = "./data/qdrant_db"
DEFAULT_COLLECTION = "recall_memories"
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-2"
DEFAULT_EMBEDDING_DIM = 768

USER_ID_PATTERN = re.compile(r"[A-Za-z0-9_.@+-]{1,128}")


# ---------------------------------------------------------------- errors

class MemoryStoreError(Exception):
    """Base class. Catch this to keep the app running."""


class InvalidInputError(MemoryStoreError, ValueError):
    pass


class MemoryNotFoundError(MemoryStoreError, LookupError):
    """The ID does not exist, or belongs to another user."""


class DuplicateMemoryError(MemoryStoreError):
    pass


class EmbeddingError(MemoryStoreError):
    pass


class DatabaseError(MemoryStoreError):
    pass


# ---------------------------------------------------------------- embeddings

class GeminiEmbedder:
    """Callable: embedder(text, is_query) -> list[float]."""

    def __init__(self, model=None, dimension=None):
        self.model = model or os.getenv("GEMINI_EMBEDDING_MODEL") or DEFAULT_EMBEDDING_MODEL
        try:
            self.dimension = int(
                dimension or os.getenv("GEMINI_EMBEDDING_DIM") or DEFAULT_EMBEDDING_DIM
            )
        except ValueError:
            raise InvalidInputError("GEMINI_EMBEDDING_DIM must be a whole number")
        self._client = None

    def _get_client(self):
        if self._client is None:
            api_key = os.getenv("GEMINI_API_KEY")
            if not api_key:
                raise EmbeddingError("GEMINI_API_KEY is missing from .env")
            from google import genai
            self._client = genai.Client(api_key=api_key)
        return self._client

    def __call__(self, text, is_query=False):
        from google.genai import types

        client = self._get_client()
        config = {"output_dimensionality": self.dimension}

        if "embedding-001" in self.model:
            config["task_type"] = "RETRIEVAL_QUERY" if is_query else "RETRIEVAL_DOCUMENT"
        elif is_query:
            # gemini-embedding-2 takes the task as part of the text
            text = f"task: search result | query: {text}"
        else:
            text = f"title: none | text: {text}"

        try:
            response = client.models.embed_content(
                model=self.model,
                contents=text,
                config=types.EmbedContentConfig(**config),
            )
            return list(response.embeddings[0].values)
        except Exception as exc:
            raise EmbeddingError(f"Gemini embedding request failed: {exc}") from exc


# ---------------------------------------------------------------- helpers

def _now():
    return datetime.now(timezone.utc).isoformat()


def _check_user_id(user_id):
    if not isinstance(user_id, str) or not USER_ID_PATTERN.fullmatch(user_id):
        raise InvalidInputError(
            "user_id must be 1-128 characters: letters, digits and _ . @ + - (no spaces)"
        )
    return user_id


def _check_memory_id(memory_id):
    try:
        return str(uuid.UUID(str(memory_id)))
    except ValueError:
        raise MemoryNotFoundError(f"Memory not found: {memory_id!r}")


def _check_fact(fact):
    if not isinstance(fact, str) or not fact.strip():
        raise InvalidInputError("Memory text (fact) cannot be empty")
    return fact.strip()


def _fact_key(fact):
    """Same key for facts differing only in case, spacing or a final full stop."""
    normalized = " ".join(fact.split()).casefold().rstrip(".!")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _confidence(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.8
    if not math.isfinite(value):
        return 0.8
    return max(0.0, min(1.0, float(value)))


def _user_filter(user_id, *conditions):
    """The single place where user isolation is built into a query."""
    owner = models.FieldCondition(key="user_id", match=models.MatchValue(value=user_id))
    return models.Filter(must=[owner, *conditions])


def _match(key, value):
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


def _to_record(point):
    payload = point.payload
    record = {
        "id": str(point.id),
        **{
            key: payload.get(key)
            for key in (
                "user_id", "fact", "topic", "status", "confidence", "source",
                "created_at", "last_updated",
            )
        },
        "metadata": dict(payload.get("metadata") or {}),
    }
    return record


def _create_client(path):
    """The only place to change when moving to Qdrant Cloud."""
    mode = (os.getenv("QDRANT_MODE") or "local").strip().lower()
    if mode != "local":
        raise DatabaseError(f"Unsupported QDRANT_MODE {mode!r}; only 'local' is implemented")

    path = Path(path or os.getenv("QDRANT_LOCAL_PATH") or DEFAULT_PATH)
    if not path.is_absolute():
        path = ROOT_DIR / path  # same database wherever the app is started from

    try:
        path.mkdir(parents=True, exist_ok=True)
        return QdrantClient(path=str(path))
    except Exception as exc:
        raise DatabaseError(
            f"Could not open Qdrant database at {path}. Only one process can use it "
            f"at a time, so close other running copies of the app. Details: {exc}"
        ) from exc


# ---------------------------------------------------------------- store

class MemoryStore:

    def __init__(self, path=None, collection=None, embedder=None, dimension=None):
        self.collection = collection or os.getenv("QDRANT_COLLECTION") or DEFAULT_COLLECTION
        self.embedder = embedder or GeminiEmbedder(dimension=dimension)
        self.dimension = int(
            dimension or getattr(self.embedder, "dimension", DEFAULT_EMBEDDING_DIM)
        )
        if self.dimension <= 0:
            raise InvalidInputError("Vector dimension must be positive")
        self.embedding_model = getattr(self.embedder, "model", "custom")
        self._lock = threading.RLock()  # Streamlit runs sessions in threads
        self.client = _create_client(path)
        try:
            self._ensure_collection()
        except Exception:
            self.client.close()
            raise

    def _ensure_collection(self):
        """Create the collection if missing. Never deletes or recreates data."""
        if not self.client.collection_exists(self.collection):
            self.client.create_collection(
                self.collection,
                vectors_config=models.VectorParams(
                    size=self.dimension, distance=models.Distance.COSINE
                ),
            )
        else:
            vectors = self.client.get_collection(self.collection).config.params.vectors
            if (
                not isinstance(vectors, models.VectorParams)
                or vectors.size != self.dimension
                or vectors.distance != models.Distance.COSINE
            ):
                raise DatabaseError(
                    f"Collection {self.collection!r} does not match the expected "
                    f"{self.dimension}-dimension cosine setup. It was left untouched; "
                    "fix GEMINI_EMBEDDING_DIM or use another QDRANT_COLLECTION."
                )
            points, _ = self.client.scroll(self.collection, limit=1, with_payload=True)
            if points:
                stored = points[0].payload.get("embedding_model")
                if stored and stored != self.embedding_model:
                    raise DatabaseError(
                        f"Memories were embedded with {stored!r} but the current model "
                        f"is {self.embedding_model!r}. Vectors from different models "
                        "cannot be compared."
                    )

        with warnings.catch_warnings():
            # Local mode ignores payload indexes; a Qdrant server uses them.
            warnings.filterwarnings("ignore", message=".*[Pp]ayload indexes.*")
            self.client.create_payload_index(
                self.collection,
                field_name="user_id",
                field_schema=models.PayloadSchemaType.KEYWORD,
            )

    def _embed(self, text, is_query=False):
        try:
            vector = self.embedder(text, is_query)
        except MemoryStoreError:
            raise
        except Exception as exc:
            raise EmbeddingError(f"Embedding generation failed: {exc}") from exc

        try:
            vector = [float(x) for x in vector]
        except (TypeError, ValueError):
            raise EmbeddingError("Embedding is not a list of numbers")

        if len(vector) != self.dimension:
            raise EmbeddingError(
                f"Embedding has {len(vector)} dimensions, expected {self.dimension}"
            )
        if not all(math.isfinite(x) for x in vector) or not any(vector):
            raise EmbeddingError("Embedding contains invalid values")
        return vector

    def _scroll_all(self, scroll_filter):
        points, offset = [], None
        with self._lock:
            while True:
                batch, offset = self.client.scroll(
                    self.collection,
                    scroll_filter=scroll_filter,
                    limit=256,
                    offset=offset,
                    with_payload=True,
                )
                points.extend(batch)
                if offset is None:
                    return points

    def _find_by_fact(self, user_id, fact):
        points = self._scroll_all(_user_filter(user_id, _match("fact_key", _fact_key(fact))))
        return _to_record(points[0]) if points else None

    def _get_point(self, user_id, memory_id):
        memory_id = _check_memory_id(memory_id)
        points = self._scroll_all(
            _user_filter(user_id, models.HasIdCondition(has_id=[memory_id]))
        )
        if not points:
            raise MemoryNotFoundError(f"Memory not found: {memory_id!r}")
        return points[0]

    # ---- create

    def add_memory(self, user_id, memory, metadata=None):
        """
        Store one memory (a string, or a dict from extract_memories).
        If this user already has the same fact, the existing record is returned.
        """
        _check_user_id(user_id)
        if isinstance(memory, str):
            memory = {"fact": memory}
        if not isinstance(memory, dict):
            raise InvalidInputError("memory must be a string or a dict")

        fact = _check_fact(memory.get("fact"))
        existing = self._find_by_fact(user_id, fact)
        if existing:
            return existing

        vector = self._embed(fact)
        now = _now()
        payload = {
            "user_id": user_id,
            "fact": fact,
            "fact_key": _fact_key(fact),
            "topic": memory.get("topic") or "General",
            "status": memory.get("status") or "active",
            "confidence": _confidence(memory.get("confidence")),
            "source": memory.get("source") or "conversation",
            "created_at": now,
            "last_updated": now,
            "metadata": {**(memory.get("metadata") or {}), **(metadata or {})},
            "embedding_model": self.embedding_model,
        }
        point = models.PointStruct(id=str(uuid.uuid4()), vector=vector, payload=payload)

        with self._lock:
            existing = self._find_by_fact(user_id, fact)
            if existing:
                return existing
            self.client.upsert(self.collection, points=[point])
        return _to_record(point)

    def add_memories(self, user_id, memories):
        return [self.add_memory(user_id, memory) for memory in memories]

    # ---- read

    def get_memory(self, user_id, memory_id):
        _check_user_id(user_id)
        return _to_record(self._get_point(user_id, memory_id))

    def list_memories(self, user_id):
        """All of one user's memories, oldest first."""
        _check_user_id(user_id)
        records = [_to_record(p) for p in self._scroll_all(_user_filter(user_id))]
        return sorted(records, key=lambda r: r["created_at"])

    def search_memories(self, user_id, query, top_k=5, score_threshold=None):
        """Most similar memories first. Each record also has a 'score'."""
        _check_user_id(user_id)
        if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
            raise InvalidInputError("top_k must be a positive whole number")
        if not isinstance(query, str) or not query.strip():
            return []
        if not self._scroll_all(_user_filter(user_id)):
            return []  # nothing to search, so skip the API call

        vector = self._embed(query.strip(), is_query=True)
        with self._lock:
            hits = self.client.query_points(
                self.collection,
                query=vector,
                query_filter=_user_filter(user_id),
                limit=top_k,
                score_threshold=score_threshold,
                with_payload=True,
            ).points
        return [{**_to_record(hit), "score": hit.score} for hit in hits]

    # ---- update

    def update_memory(self, user_id, memory_id, changes, metadata=None):
        """
        Update a memory. `changes` is a new fact string, or a dict such as the
        result of resolve_memory_update. ID, owner and created_at never change.
        """
        _check_user_id(user_id)
        if isinstance(changes, str):
            changes = {"fact": changes}
        if not isinstance(changes, dict):
            raise InvalidInputError("changes must be a string or a dict")

        point = self._get_point(user_id, memory_id)
        old_fact = point.payload["fact"]
        fact = _check_fact(changes.get("fact", old_fact))

        vector = self._embed(fact) if fact != old_fact else None

        with self._lock:
            # Re-read: it may have been changed or deleted while we were embedding
            point = self._get_point(user_id, memory_id)
            if point.payload["fact"] != old_fact:
                raise DatabaseError("Memory changed during the update; please retry")

            duplicate = self._find_by_fact(user_id, fact)
            if duplicate and duplicate["id"] != str(point.id):
                raise DuplicateMemoryError(
                    f"Another memory already holds this fact: {duplicate['id']}"
                )

            payload = dict(point.payload)
            for key in ("topic", "status", "source"):
                if changes.get(key):
                    payload[key] = changes[key]
            if "confidence" in changes:
                payload["confidence"] = _confidence(changes["confidence"])
            payload["metadata"] = {
                **(payload.get("metadata") or {}),
                **(changes.get("metadata") or {}),
                **(metadata or {}),
            }
            payload.update(
                fact=fact, fact_key=_fact_key(fact), user_id=user_id, last_updated=_now()
            )

            if vector is None:
                vector = self.client.retrieve(
                    self.collection, ids=[point.id], with_vectors=True
                )[0].vector

            new_point = models.PointStruct(id=point.id, vector=vector, payload=payload)
            self.client.upsert(self.collection, points=[new_point])
        return _to_record(new_point)

    # ---- delete

    def delete_memory(self, user_id, memory_id):
        """Delete one memory. Raises MemoryNotFoundError if it isn't this user's."""
        _check_user_id(user_id)
        with self._lock:
            point = self._get_point(user_id, memory_id)
            self.client.delete(
                self.collection,
                points_selector=models.FilterSelector(
                    filter=_user_filter(user_id, models.HasIdCondition(has_id=[point.id]))
                ),
            )
        return True

    def delete_user_memories(self, user_id):
        """Delete everything belonging to one user. Returns how many were removed."""
        _check_user_id(user_id)
        with self._lock:
            count = self.client.count(
                self.collection, count_filter=_user_filter(user_id), exact=True
            ).count
            if count:
                self.client.delete(
                    self.collection,
                    points_selector=models.FilterSelector(filter=_user_filter(user_id)),
                )
        return count

    def close(self):
        self.client.close()


@lru_cache(maxsize=1)
def get_memory_store():
    """Shared instance. Use this in the app: local mode allows one client per folder."""
    store = MemoryStore()
    atexit.register(store.close)
    return store
