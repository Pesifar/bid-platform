"""Qdrant 向量库 — 解决方案类文档无法靠文件名精准匹配的问题"""

from __future__ import annotations

import uuid

from qdrant_client import QdrantClient
from qdrant_client.http import models as qmodels

from app.config import get_settings

settings = get_settings()


class VectorStore:
    def __init__(self):
        self.collection = settings.qdrant_collection
        self.available = False
        self.client = None
        if settings.search_backend == "local":
            return
        try:
            self.client = QdrantClient(url=settings.qdrant_url, timeout=2)
            self.client.get_collections()
            self.available = True
        except Exception:
            self.client = None
            self.available = False

    def ensure_collection(self):
        if not self.available or not self.client:
            return
        try:
            exists = self.client.collection_exists(self.collection)
            if not exists:
                self.client.create_collection(
                    collection_name=self.collection,
                    vectors_config=qmodels.VectorParams(
                        size=settings.embedding_dim,
                        distance=qmodels.Distance.COSINE,
                    ),
                )
        except Exception:
            self.available = False

    def upsert(
        self,
        *,
        vector: list[float],
        asset_id: str,
        chunk_id: str,
        content: str,
        metadata: dict,
    ) -> str:
        point_id = str(uuid.uuid4())
        if not self.available or not self.client:
            return point_id
        self.client.upsert(
            collection_name=self.collection,
            points=[
                qmodels.PointStruct(
                    id=point_id,
                    vector=vector,
                    payload={
                        "asset_id": asset_id,
                        "chunk_id": chunk_id,
                        "content": content,
                        **metadata,
                    },
                )
            ],
        )
        return point_id

    def search(
        self,
        query_vector: list[float],
        *,
        domain: str | None = None,
        top_k: int = 5,
    ) -> list[dict]:
        if not self.available or not self.client:
            return []
        query_filter = None
        if domain and domain != "general":
            query_filter = qmodels.Filter(
                must=[qmodels.FieldCondition(key="domain", match=qmodels.MatchValue(value=domain))]
            )

        results = self.client.search(
            collection_name=self.collection,
            query_vector=query_vector,
            query_filter=query_filter,
            limit=top_k,
        )

        hits = []
        for point in results:
            payload = point.payload or {}
            hits.append(
                {
                    "asset_id": payload.get("asset_id"),
                    "chunk_id": payload.get("chunk_id"),
                    "content": payload.get("content", ""),
                    "score": point.score,
                    "metadata": {k: v for k, v in payload.items() if k not in ("content",)},
                }
            )
        return hits
