"""Elasticsearch 全文检索 — 解决文件名搜索不准、无法搜正文/数字的问题"""

from __future__ import annotations

from elasticsearch import Elasticsearch, NotFoundError

from app.config import get_settings

settings = get_settings()


class ElasticsearchStore:
    def __init__(self):
        self.materials_index = settings.es_index_materials
        self.solutions_index = settings.es_index_solutions
        self.available = False
        self.client = None
        if settings.search_backend == "local":
            return
        try:
            self.client = Elasticsearch(settings.elasticsearch_url, request_timeout=2)
            self.available = bool(self.client.ping())
        except Exception:
            self.client = None
            self.available = False

    def ensure_indices(self):
        if not self.available or not self.client:
            return
        try:
            for index in (self.materials_index, self.solutions_index):
                if not self.client.indices.exists(index=index):
                    self.client.indices.create(
                        index=index,
                        body={
                            "mappings": {
                                "properties": {
                                    "asset_id": {"type": "keyword"},
                                    "title": {"type": "text"},
                                    "content": {"type": "text"},
                                    "category": {"type": "keyword"},
                                    "domain": {"type": "keyword"},
                                    "metadata": {"type": "object", "enabled": True},
                                }
                            }
                        },
                    )
        except Exception:
            self.available = False

    def index_chunk(
        self,
        *,
        doc_id: str,
        asset_id: str,
        title: str,
        content: str,
        category: str,
        domain: str,
        metadata: dict,
    ) -> str:
        if not self.available:
            return doc_id
        index = self.materials_index if category == "material" else self.solutions_index
        self.client.index(
            index=index,
            id=doc_id,
            document={
                "asset_id": asset_id,
                "title": title,
                "content": content,
                "category": category,
                "domain": domain,
                "metadata": metadata,
            },
        )
        return doc_id

    def search(
        self,
        query: str,
        *,
        category: str | None = None,
        domain: str | None = None,
        top_k: int = 5,
    ) -> list[dict]:
        if not self.available:
            return []
        indices = []
        if category == "material":
            indices = [self.materials_index]
        elif category == "solution":
            indices = [self.solutions_index]
        else:
            indices = [self.materials_index, self.solutions_index]

        filters = []
        if domain:
            filters.append({"term": {"domain": domain}})

        body = {
            "query": {
                "bool": {
                    "must": [
                        {
                            "multi_match": {
                                "query": query,
                                "fields": ["title^3", "content", "metadata.topics"],
                            }
                        }
                    ],
                    "filter": filters,
                }
            },
            "size": top_k,
        }

        try:
            resp = self.client.search(index=",".join(indices), body=body)
        except NotFoundError:
            return []

        hits = []
        for hit in resp["hits"]["hits"]:
            src = hit["_source"]
            hits.append(
                {
                    "asset_id": src["asset_id"],
                    "title": src["title"],
                    "category": src["category"],
                    "domain": src["domain"],
                    "snippet": src["content"][:300],
                    "score": hit["_score"],
                    "metadata": src.get("metadata", {}),
                }
            )
        return hits
