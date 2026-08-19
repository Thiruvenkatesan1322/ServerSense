"""
Vector-store abstraction for ServerSense AI.

Provides a single, backend-agnostic interface over either:

    'chroma' -> ChromaDB HttpClient (the legacy 'old'-mode store)
    'qdrant' -> Qdrant (the 'new'-mode store)

The active backend follows config.VECTOR_DB (derived from the master mode
switch). Collections are always created with config.EMBEDDING_DIM so the two
embedding providers never collide on vector size.

Query results are normalised to a plain list of dicts::

    [{"id": str, "similarity": float, "document": str, "metadata": dict}, ...]

so callers do not need to know which backend is in use.
"""
import uuid
from typing import Dict, List, Optional

import config

# Stable namespace so the same string id always maps to the same Qdrant UUID.
_ID_NAMESPACE = uuid.UUID("6f4a1e22-1c3d-4e2a-9b7f-2f0c9a1d8e10")


def _to_point_id(raw_id: str) -> str:
    """Qdrant point ids must be int or UUID; map arbitrary strings to a UUID."""
    return str(uuid.uuid5(_ID_NAMESPACE, raw_id))


class ChromaVectorStore:
    """ChromaDB-backed implementation (legacy / 'old' mode)."""

    def __init__(self):
        import os
        os.environ["ANONYMIZED_TELEMETRY"] = "False"
        os.environ["CHROMA_TELEMETRY"] = "False"
        import chromadb
        self._chromadb = chromadb
        self.client = chromadb.HttpClient(
            host=config.CHROMA_HOST,
            port=config.CHROMA_PORT,
            settings=chromadb.Settings(anonymized_telemetry=False),
        )
        self._collections: Dict = {}

    def ensure_collection(self, name: str):
        if name not in self._collections:
            self._collections[name] = self.client.get_or_create_collection(
                name=name,
                metadata={"hnsw:space": "cosine"},
            )
        return self._collections[name]

    def upsert(self, name, ids, embeddings, documents, metadatas):
        col = self.ensure_collection(name)
        col.upsert(
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas,
        )

    def query(self, name, embedding, n_results=5, where: Optional[Dict] = None):
        col = self.ensure_collection(name)
        where_clause = where or None
        if where and len(where) > 1:
            where_clause = {"$and": [{key: value} for key, value in where.items()]}
        res = col.query(
            query_embeddings=[embedding],
            n_results=n_results,
            where=where_clause,
        )
        out = []
        ids = res.get("ids", [[]])[0]
        for i in range(len(ids)):
            out.append({
                "id": ids[i],
                "similarity": 1.0 - res["distances"][0][i],
                "document": res["documents"][0][i],
                "metadata": res["metadatas"][0][i] or {},
            })
        return out

    def count(self, name) -> int:
        try:
            return self.ensure_collection(name).count()
        except Exception:
            return 0

    def reset_collection(self, name: str):
        """Drop and recreate a collection (used by seeders)."""
        try:
            self.client.delete_collection(name=name)
        except Exception:
            pass
        self._collections.pop(name, None)
        return self.ensure_collection(name)

    def delete_where(self, name: str, where: Dict) -> int:
        """Delete points in a collection matching an exact-match metadata filter."""
        col = self.ensure_collection(name)
        where_clause = where
        if where and len(where) > 1:
            where_clause = {"$and": [{key: value} for key, value in where.items()]}
        before = self.count(name)
        col.delete(where=where_clause)
        return max(0, before - self.count(name))


class QdrantVectorStore:
    """Qdrant-backed implementation ('new' mode)."""

    def __init__(self):
        from qdrant_client import QdrantClient
        from qdrant_client import models as qmodels
        self._qmodels = qmodels
        if config.QDRANT_URL:
            self.client = QdrantClient(
                url=config.QDRANT_URL,
                api_key=config.QDRANT_API_KEY or None,
            )
        else:
            self.client = QdrantClient(
                host=config.QDRANT_HOST,
                port=config.QDRANT_PORT,
                api_key=config.QDRANT_API_KEY or None,
            )
        self.prefix = config.QDRANT_COLLECTION_PREFIX
        self.dim = config.EMBEDDING_DIM
        self._ensured = set()

    def _cname(self, name: str) -> str:
        return f"{self.prefix}{name}"

    def ensure_collection(self, name: str):
        cname = self._cname(name)
        if cname in self._ensured:
            return cname
        if not self.client.collection_exists(cname):
            self.client.create_collection(
                collection_name=cname,
                vectors_config=self._qmodels.VectorParams(
                    size=self.dim,
                    distance=self._qmodels.Distance.COSINE,
                ),
            )
        self._ensured.add(cname)
        return cname

    def upsert(self, name, ids, embeddings, documents, metadatas):
        cname = self.ensure_collection(name)
        points = []
        for i, raw_id in enumerate(ids):
            payload = dict(metadatas[i] or {})
            payload["_id"] = raw_id
            payload["document"] = documents[i]
            points.append(self._qmodels.PointStruct(
                id=_to_point_id(raw_id),
                vector=embeddings[i],
                payload=payload,
            ))
        self.client.upsert(collection_name=cname, points=points)

    def _build_filter(self, where: Optional[Dict]):
        if not where:
            return None
        must = [
            self._qmodels.FieldCondition(
                key=k, match=self._qmodels.MatchValue(value=v)
            )
            for k, v in where.items()
        ]
        return self._qmodels.Filter(must=must)

    def query(self, name, embedding, n_results=5, where: Optional[Dict] = None):
        cname = self.ensure_collection(name)
        hits = self.client.query_points(
            collection_name=cname,
            query=embedding,
            limit=n_results,
            query_filter=self._build_filter(where),
            with_payload=True,
        ).points
        out = []
        for h in hits:
            payload = h.payload or {}
            out.append({
                "id": payload.get("_id", str(h.id)),
                "similarity": h.score,
                "document": payload.get("document", ""),
                "metadata": {k: v for k, v in payload.items()
                             if k not in ("_id", "document")},
            })
        return out

    def count(self, name) -> int:
        try:
            cname = self.ensure_collection(name)
            return self.client.count(collection_name=cname).count
        except Exception:
            return 0

    def reset_collection(self, name: str):
        """Drop and recreate a collection (used by seeders)."""
        cname = self._cname(name)
        try:
            self.client.delete_collection(collection_name=cname)
        except Exception:
            pass
        self._ensured.discard(cname)
        return self.ensure_collection(name)

    def delete_where(self, name: str, where: Dict) -> int:
        """Delete points in a collection matching an exact-match metadata filter."""
        cname = self.ensure_collection(name)
        before = self.count(name)
        self.client.delete(
            collection_name=cname,
            points_selector=self._qmodels.FilterSelector(
                filter=self._build_filter(where),
            ),
        )
        return max(0, before - self.count(name))


_STORE = None


def get_vector_store():
    """Return the singleton vector store for the active backend."""
    global _STORE
    if _STORE is None:
        if config.VECTOR_DB == "qdrant":
            _STORE = QdrantVectorStore()
        else:
            _STORE = ChromaVectorStore()
    return _STORE
