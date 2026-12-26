"""The searchable index, in Qdrant."""

import atexit
import hashlib
import warnings
from typing import Literal

from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from .embed import Embedder, bm25_document, bm25_query
from .models import Chunk, ParsedPaper
from .structure import STRUCTURE_VERSION

Mode = Literal["dense", "bm25", "hybrid"]


INDEX_DOWN = (ResponseHandlingException, UnexpectedResponse)  # what a missing or failing Qdrant server raises


class IndexNotReady(RuntimeError):
    pass


class PaperIndex:
    """One collection per (embedding model, chunker version), so vectors from two versions never mix."""

    def __init__(self, client: QdrantClient, embedder: Embedder):
        self.client, self.embedder = client, embedder
        key = hashlib.sha256(f"{embedder.name}/{STRUCTURE_VERSION}".encode()).hexdigest()[:10]
        self.collection = f"rpa_{key}"

    def create(self) -> None:
        if self.client.collection_exists(self.collection):
            return
        self.client.create_collection(
            self.collection,
            vectors_config={"dense": models.VectorParams(size=self.embedder.dim, distance=models.Distance.COSINE)},
            sparse_vectors_config={"bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)},
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # the embedded store has no payload indexes and says so every time
            self.client.create_payload_index(self.collection, "paper_id", models.PayloadSchemaType.KEYWORD)

    def add(self, paper: ParsedPaper) -> int:
        """Adds a paper, replacing whatever was stored for it."""
        self.create()
        chunks = [c for c in paper.chunks if c.searchable]
        # The title and section go into the vector: "the accuracy is 92.5%" means little without them.
        texts = [f"{paper.meta.label}\n{c.section}\n{c.text}" for c in chunks]
        points = []
        for chunk, text, dense in zip(chunks, texts, self.embedder.documents(texts), strict=True):
            indices, values = bm25_document(text)
            points.append(
                models.PointStruct(
                    id=chunk.chunk_id,
                    payload=chunk.model_dump(),
                    vector={"dense": dense, "bm25": models.SparseVector(indices=indices, values=values)},
                )
            )
        # Never delete the previous paper before its replacement is accepted.
        if points:
            self.client.upsert(self.collection, points, wait=True)
            stale = _only(paper.meta.paper_id)
            stale.must_not = [models.HasIdCondition(has_id=[chunk.chunk_id for chunk in chunks])]
            self.client.delete(self.collection, models.FilterSelector(filter=stale), wait=True)
        else:
            self.remove(paper.meta.paper_id)
        return len(points)

    def remove(self, paper_id: str) -> None:
        self.client.delete(self.collection, models.FilterSelector(filter=_only(paper_id)), wait=True)

    def search(self, query: str, limit: int = 8, mode: Mode = "hybrid") -> list[Chunk]:
        self.require()
        indices, values = bm25_query(query)
        sparse = models.SparseVector(indices=indices, values=values)
        if mode == "bm25":
            hits = self.client.query_points(self.collection, query=sparse, using="bm25", limit=limit)
        elif mode == "dense":
            hits = self.client.query_points(
                self.collection, query=self.embedder.query(query), using="dense", limit=limit
            )
        else:
            depth = max(4 * limit, 30)
            hits = self.client.query_points(
                self.collection,
                limit=limit,
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                prefetch=[
                    models.Prefetch(query=self.embedder.query(query), using="dense", limit=depth),
                    models.Prefetch(query=sparse, using="bm25", limit=depth),
                ],
            )
        return [Chunk.model_validate(p.payload) for p in hits.points]

    def count(self, paper_id: str | None = None) -> int:
        if not self.client.collection_exists(self.collection):
            return 0
        return self.client.count(self.collection, count_filter=_only(paper_id) if paper_id else None).count

    def require(self) -> None:
        if self.client.collection_exists(self.collection):
            return
        others = [c.name for c in self.client.get_collections().collections if c.name.startswith("rpa_")]
        why = (
            "the index was built with a different embedding model or chunker"
            if others
            else "nothing has been indexed yet"
        )
        raise IndexNotReady(f"{why}; run `rpa ingest`")


def _only(paper_id: str) -> models.Filter:
    return models.Filter(must=[models.FieldCondition(key="paper_id", match=models.MatchValue(value=paper_id))])


def connect(url: str, api_key: str, local_path: str) -> QdrantClient:
    if url:
        return QdrantClient(url=url, api_key=api_key or None, timeout=30)
    try:
        client = QdrantClient(path=local_path)
        atexit.register(client.close)  # left to the interpreter's shutdown, closing prints a stack trace
        return client
    except RuntimeError as e:
        if "already accessed" in str(e):
            raise IndexNotReady(
                "another process has the embedded index open. Stop it, or run a Qdrant server and set "
                "RPA_QDRANT_URL to share the index"
            ) from e
        raise
