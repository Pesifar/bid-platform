"""混合匹配：结构化素材走 ES/本地全文，方案类走向量语义检索"""

from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from app.config import get_settings
from app.knowledge.es_store import ElasticsearchStore
from app.knowledge.local_search import LocalSearchStore
from app.knowledge.vector_store import VectorStore
from app.schemas.bid import MatchedAsset
from app.services.llm_service import LLMService

settings = get_settings()


class MatchingService:
    STRUCTURED_SECTIONS = {"商务", "资格", "资质", "财务", "营业执照", "纳税", "社保"}
    CASE_KEYWORDS = {"案例", "业绩", "合同", "项目经验", "同类项目", "验收"}
    SOLUTION_KEYWORDS = {"技术", "方案", "运维", "安全", "驻场", "服务承诺", "SLA", "人员", "团队"}

    def __init__(self, db: Optional[Session] = None):
        self.db = db
        self.llm = LLMService()
        self.es = ElasticsearchStore()
        self.vector = VectorStore()
        self.local = LocalSearchStore(db) if db else None

    def match_requirement(
        self,
        *,
        title: str,
        description: str,
        section: str,
        domain: str = "general",
    ) -> list[MatchedAsset]:
        query = f"{title}\n{description}"
        combined = f"{section} {title} {description}"

        if any(k in combined for k in self.CASE_KEYWORDS):
            assets = self._match_case(query, domain)
            if assets:
                return assets

        if any(k in combined for k in self.STRUCTURED_SECTIONS):
            return self.match_structured(query, domain)

        if any(k in combined for k in self.SOLUTION_KEYWORDS):
            return self.match_solution(query, domain)

        # 默认：先方案向量，再全文
        assets = self.match_solution(query, domain)
        return assets if assets else self.match_structured(query, domain)

    def match_structured(
        self, query: str, domain: str, category: str = "material"
    ) -> list[MatchedAsset]:
        hits = self._search_text(query, category, domain)
        if not hits and domain != "general":
            hits = self._search_text(query, category, "general")
        return self._to_assets(hits, "metadata")

    def match_solution(self, query: str, domain: str) -> list[MatchedAsset]:
        hits = self._search_vector(query, domain)
        if not hits and domain != "general":
            hits = self._search_vector(query, "general")
        return self._to_assets(hits, "vector")

    def _match_case(self, query: str, domain: str) -> list[MatchedAsset]:
        hits = self._search_text(query, "case", domain)
        if not hits:
            hits = self._search_text(query, "case", "general")
        if not hits:
            hits = self._search_vector(query, domain)
        return self._to_assets(hits, "case")

    def _search_text(self, query: str, category: str, domain: str) -> list[dict]:
        if self.es.available and settings.search_backend != "local":
            hits = self.es.search(
                query, category=category, domain=domain, top_k=settings.match_top_k
            )
            if hits:
                return hits
        if self.local:
            return self.local.search_text(
                query, category=category, domain=domain, top_k=settings.match_top_k
            )
        return []

    def _search_vector(self, query: str, domain: str) -> list[dict]:
        if self.vector.available and settings.search_backend != "local":
            query_vec = self.llm.embed([query])[0]
            hits = self.vector.search(
                query_vector=query_vec, domain=domain, top_k=settings.match_top_k
            )
            if hits:
                return hits
        if self.local:
            return self.local.search_vector(query, domain=domain, top_k=settings.match_top_k)
        return []

    def _to_assets(self, hits: list[dict], match_type: str) -> list[MatchedAsset]:
        assets = []
        for h in hits:
            score = float(h["score"])
            if match_type == "vector" and score < settings.match_score_threshold:
                continue
            if match_type in ("metadata", "case") and score < 0.3:
                continue
            if match_type == "vector":
                conf = min(score, 1.0)
            else:
                conf = min(score / 5.0, 1.0)
            assets.append(
                MatchedAsset(
                    asset_id=h["asset_id"],
                    title=h.get("title") or h.get("metadata", {}).get("title", "素材"),
                    file_path=h.get("metadata", {}).get("file_path"),
                    chunk_text=h.get("snippet") or h.get("content"),
                    confidence=conf,
                    match_type=match_type,
                )
            )
        return assets
