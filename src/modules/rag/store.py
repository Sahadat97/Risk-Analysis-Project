"""Where the document vectors are searched. Both stores answer the same question: which rows are nearest to a query vector,
optionally only among the documents of one kind. Rows are positions in the corpus, so the rest of the pipeline does not change.

`NumpyStore` is the original exact search in memory. `QdrantStore` keeps the vectors in a Qdrant collection on disk (local mode,
no server) or on a Qdrant server, and filters by kind inside the search. Install it with `pip install -r requirements-vector.txt`."""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np


class NumpyStore:
    name = "numpy"

    def __init__(self, vectors: np.ndarray, kinds: np.ndarray):
        self.vectors, self.kinds = vectors, kinds

    def search(self, qv: np.ndarray, k: int, kind: str | None = None) -> list[int]:
        rows = np.arange(len(self.kinds)) if kind is None else np.flatnonzero(self.kinds == kind)
        top = np.argsort(-(self.vectors[rows] @ qv), kind="stable")[:k]
        return [int(rows[i]) for i in top]


class QdrantStore:
    """`exact: true` scans every vector, as NumpyStore does; false uses the HNSW index, which is faster and may miss a neighbour.
    Local mode (path) always scans every vector; the index is used only with a server (url)."""
    name = "qdrant"

    def __init__(self, settings: dict, root: Path, vectors: np.ndarray, kinds: np.ndarray, ids: list[str], model: str):
        try:
            from qdrant_client import QdrantClient
        except ImportError as exc:
            raise ImportError("the qdrant backend needs qdrant-client: pip install -r requirements-vector.txt") from exc
        self.collection, self.exact = settings.get("collection", "rag"), bool(settings.get("exact", False))
        self.local = not settings.get("url")
        if settings.get("url"):
            self.client = QdrantClient(url=settings["url"])
            marker = None
        else:
            path = root / settings.get("path", "data/clean/qdrant")
            path.mkdir(parents=True, exist_ok=True)
            self.client, marker = QdrantClient(path=str(path)), path / f"{self.collection}.fingerprint"
        self._sync(vectors, kinds, ids, model, marker)

    def _sync(self, vectors, kinds, ids, model, marker: Path | None) -> None:
        """Fills the collection when it is missing or does not match the documents and vectors (a hash of ids, kinds, model and vectors)."""
        from qdrant_client import models as q
        h = hashlib.sha256(model.encode())
        for part in ("\x00".join(ids).encode(), "\x00".join(map(str, kinds)).encode(), np.ascontiguousarray(vectors, dtype=np.float32).tobytes()):
            h.update(part)
        fingerprint = h.hexdigest()
        if marker is None:  # a server: the fingerprint is kept in the collection's own metadata
            info = self.client.get_collection(self.collection) if self.client.collection_exists(self.collection) else None
            current = (info.config.metadata or {}).get("fingerprint") if info else None
        else:
            current = marker.read_text() if marker.exists() and self.client.collection_exists(self.collection) else None
        if current == fingerprint:
            return
        if self.client.collection_exists(self.collection):
            self.client.delete_collection(self.collection)
        self.client.create_collection(self.collection, vectors_config=q.VectorParams(size=vectors.shape[1], distance=q.Distance.COSINE),
                                      metadata={"fingerprint": fingerprint})
        self.client.create_payload_index(self.collection, "kind", q.PayloadSchemaType.KEYWORD)  # filtered searches stay fast on a server
        step = 2000
        for start in range(0, len(vectors), step):
            stop = min(start + step, len(vectors))
            self.client.upsert(self.collection, points=q.Batch(ids=list(range(start, stop)), vectors=vectors[start:stop].tolist(),
                                                               payloads=[{"kind": str(k), "doc_id": d} for k, d in zip(kinds[start:stop], ids[start:stop])]))
        if marker is not None:
            marker.write_text(fingerprint)

    def search(self, qv: np.ndarray, k: int, kind: str | None = None) -> list[int]:
        from qdrant_client import models as q
        where = None if kind is None else q.Filter(must=[q.FieldCondition(key="kind", match=q.MatchValue(value=kind))])
        hits = self.client.query_points(self.collection, query=qv.tolist(), limit=k, query_filter=where,
                                        search_params=None if self.local else q.SearchParams(exact=self.exact), with_payload=False).points
        return [int(h.id) for h in hits]

    def close(self) -> None:
        self.client.close()


def make_store(settings: dict, root: Path, vectors: np.ndarray, kinds: np.ndarray, ids: list[str]):
    cfg = settings.get("vector_store") or {}
    if cfg.get("backend", "numpy") == "numpy":
        return NumpyStore(vectors, kinds)
    if cfg["backend"] == "qdrant":
        return QdrantStore(cfg, root, vectors, kinds, ids, settings["embedding"]["model"])
    raise ValueError(f"unknown vector store {cfg['backend']!r}")
