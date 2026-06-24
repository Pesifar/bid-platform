"""本地检索后端：无 ES/Qdrant 时的 P0 降级方案"""

from __future__ import annotations

import math
import re
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.knowledge.local_embedder import get_local_embedder
from app.models.entities import KnowledgeChunk, MaterialAsset


class LocalSearchStore:
    def __init__(self, db: Session):
        self.db = db
        self.embedder = get_local_embedder()

    def search_text(
        self,
        query: str,
        *,
        category: str | None = None,
        domain: str | None = None,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        tokens = self._query_tokens(query)
        q = self.db.query(KnowledgeChunk, MaterialAsset).join(
            MaterialAsset, KnowledgeChunk.asset_id == MaterialAsset.id
        )
        if category:
            q = q.filter(MaterialAsset.category == category)
        if domain and domain != "general":
            q = q.filter(MaterialAsset.domain.in_([domain, "general"]))

        # 粗筛：任一关键词命中
        if tokens:
            clauses = [KnowledgeChunk.content.contains(t) for t in tokens[:6]]
            clauses += [MaterialAsset.title.contains(t) for t in tokens[:6]]
            q = q.filter(or_(*clauses))

        rows = q.limit(500).all()
        scored: list[tuple[float, KnowledgeChunk, MaterialAsset]] = []
        for chunk, asset in rows:
            score = self._bm25_like(query, chunk.content, asset.title)
            if score > 0:
                scored.append((score, chunk, asset))

        scored.sort(key=lambda x: x[0], reverse=True)
        hits = []
        for score, chunk, asset in scored[:top_k]:
            hits.append(
                {
                    "asset_id": asset.id,
                    "title": asset.title,
                    "category": asset.category,
                    "domain": asset.domain,
                    "snippet": chunk.content[:300],
                    "score": score,
                    "metadata": chunk.metadata_json or {},
                }
            )
        return hits

    def search_vector(
        self,
        query: str,
        *,
        domain: str | None = None,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        query_vec = self.embedder.embed([query])[0]
        q = self.db.query(KnowledgeChunk, MaterialAsset).join(
            MaterialAsset, KnowledgeChunk.asset_id == MaterialAsset.id
        ).filter(MaterialAsset.category.in_(["solution", "case"]))

        if domain and domain != "general":
            q = q.filter(MaterialAsset.domain.in_([domain, "general"]))

        rows = q.limit(1000).all()
        scored: list[tuple[float, KnowledgeChunk, MaterialAsset]] = []
        for chunk, asset in rows:
            vec = (chunk.metadata_json or {}).get("embedding")
            if not vec:
                vec = self.embedder.embed([chunk.content])[0]
            sim = self._cosine(query_vec, vec)
            if sim > 0.05:
                scored.append((sim, chunk, asset))

        scored.sort(key=lambda x: x[0], reverse=True)
        hits = []
        for score, chunk, asset in scored[:top_k]:
            hits.append(
                {
                    "asset_id": asset.id,
                    "chunk_id": chunk.id,
                    "content": chunk.content,
                    "score": score,
                    "metadata": {
                        **(chunk.metadata_json or {}),
                        "title": asset.title,
                        "file_path": asset.file_path,
                        "domain": asset.domain,
                    },
                }
            )
        return hits

    def _query_tokens(self, query: str) -> list[str]:
        return [t for t in re.split(r"\s+", query.strip()) if t]

    def _bm25_like(self, query: str, content: str, title: str) -> float:
        text = f"{title}\n{content}".lower()
        q = query.lower()
        score = 0.0
        if q in text:
            score += 3.0
        for token in self._query_tokens(q):
            if len(token) >= 2 and token in text:
                score += 1.0 + 0.1 * text.count(token)
        return score

    def _cosine(self, a: list[float], b: list[float]) -> float:
        if len(a) != len(b):
            return 0.0
        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a)) or 1.0
        nb = math.sqrt(sum(x * x for x in b)) or 1.0
        return dot / (na * nb)
