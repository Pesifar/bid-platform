"""知识库基座流水线：盘点 → 解析 → 清洗 → 元数据 → 切片 → 入库"""

from __future__ import annotations

import uuid
from pathlib import Path

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.knowledge.chunker import Chunker
from app.knowledge.cleaner import TextCleaner
from app.knowledge.es_store import ElasticsearchStore
from app.knowledge.inventory import InventoryScanner, SUPPORTED_EXT
from app.knowledge.local_search import LocalSearchStore
from app.knowledge.metadata_extractor import MetadataExtractor
from app.knowledge.parser import DocumentParser
from app.knowledge.vector_store import VectorStore
from app.models.entities import ChunkReview, HistoricalBidPackage, IngestJob, KnowledgeChunk, MaterialAsset
from app.schemas.bid import IngestStatus, MaterialCategory, SearchResult
from app.services.llm_service import LLMService

settings = get_settings()


class KnowledgePipeline:
    def __init__(self, db: Session):
        self.db = db
        self.parser = DocumentParser()
        self.cleaner = TextCleaner()
        self.chunker = Chunker()
        self.llm = LLMService()
        self.metadata = MetadataExtractor(
            llm=self.llm,
            use_llm=settings.use_llm_metadata,
        )
        self.es = ElasticsearchStore()
        self.vector = VectorStore()
        self.local = LocalSearchStore(db)
        self.scanner = InventoryScanner()

    @property
    def use_external_search(self) -> bool:
        if settings.search_backend == "local":
            return False
        if settings.search_backend == "elasticsearch":
            return self.es.available
        return self.es.available and self.vector.available

    def start_ingest(
        self,
        root_path: str,
        category: MaterialCategory | None = None,
        domain: str = "general",
        auto_classify: bool = False,
    ) -> str:
        job = IngestJob(
            id=str(uuid.uuid4()),
            root_path=root_path,
            category=category.value if category else "auto",
            domain=domain,
            status="pending",
            message="auto_classify=true" if auto_classify else None,
        )
        self.db.add(job)
        self.db.commit()
        return job.id

    def get_status(self, job_id: str) -> IngestStatus:
        job = self.db.query(IngestJob).filter(IngestJob.id == job_id).first()
        if not job:
            raise ValueError("任务不存在")
        return IngestStatus(
            job_id=job.id,
            status=job.status,
            total_files=job.total_files,
            processed_files=job.processed_files,
            failed_files=job.failed_files,
            message=job.message,
        )

    def inventory(self, root_path: str) -> dict:
        return self.scanner.scan(root_path).to_dict()

    def run_ingest(self, job_id: str):
        job = self.db.query(IngestJob).filter(IngestJob.id == job_id).first()
        if not job:
            return

        job.status = "running"
        self.es.ensure_indices()
        self.vector.ensure_collection()

        auto_classify = (job.message or "").startswith("auto_classify")
        if auto_classify or job.category == "auto":
            report = self.scanner.scan(job.root_path)
            files = report.items
            job.total_files = len(files)
            self.db.commit()
            for item in files:
                if item.doc_role in ("tender", "bid", "scoring"):
                    self._register_historical_doc(item, job.domain)
                try:
                    self._ingest_single_file(
                        Path(item.path),
                        item.category,
                        item.domain,
                        doc_role=item.doc_role,
                    )
                    job.processed_files += 1
                except Exception as exc:  # noqa: BLE001
                    job.failed_files += 1
                    job.message = f"{item.filename}: {exc}"
                self.db.commit()
        else:
            files = [
                p for p in Path(job.root_path).rglob("*")
                if p.is_file() and p.suffix.lower() in SUPPORTED_EXT
            ]
            job.total_files = len(files)
            self.db.commit()
            for path in files:
                try:
                    self._ingest_single_file(path, job.category, job.domain)
                    job.processed_files += 1
                except Exception as exc:  # noqa: BLE001
                    job.failed_files += 1
                    job.message = f"{path.name}: {exc}"
                self.db.commit()

        job.status = "completed"
        job.message = (job.message or "") + f" | backend={'es+qdrant' if self.use_external_search else 'local'}"
        self.db.commit()

    def ingest_historical_packages(self, root_path: str) -> str:
        """历史标书包：每个子目录含 招标文件 / 投标文件 / 评分表"""
        return self.start_ingest(root_path, auto_classify=True)

    def _register_historical_doc(self, item, domain: str):
        pkg_name = Path(item.path).parent.name
        existing = (
            self.db.query(HistoricalBidPackage)
            .filter(HistoricalBidPackage.name == pkg_name)
            .first()
        )
        if not existing:
            existing = HistoricalBidPackage(
                name=pkg_name,
                root_path=str(Path(item.path).parent),
                domain=domain,
            )
            self.db.add(existing)
            self.db.flush()

        field_map = {
            "tender": "tender_file",
            "bid": "bid_file",
            "scoring": "scoring_file",
        }
        attr = field_map.get(item.doc_role)
        if attr:
            setattr(existing, attr, item.path)

    def _ingest_single_file(
        self,
        path: Path,
        category: str,
        domain: str,
        doc_role: str = "asset",
    ):
        parsed = self.parser.parse_file(path)
        cleaned_text = self.cleaner.clean(parsed.full_text)
        parsed.full_text = cleaned_text
        for section in parsed.sections:
            section.content = self.cleaner.clean(section.content)

        file_meta = self.metadata.extract(
            text=cleaned_text,
            filename=path.name,
            category=category,
            domain=domain,
        )
        file_meta["doc_role"] = doc_role

        asset = MaterialAsset(
            title=parsed.title,
            category=category,
            domain=domain,
            file_path=str(path.resolve()),
            metadata_json=file_meta,
        )
        self.db.add(asset)
        self.db.flush()

        base_meta = {
            "asset_id": asset.id,
            "title": asset.title,
            "category": category,
            "domain": domain,
            "file_path": str(path.resolve()),
            "doc_role": doc_role,
        }
        chunks = self.chunker.chunk_document(parsed, base_meta)

        need_vector = category in ("solution", "case")
        texts_for_embed = [c.content for c in chunks]
        vectors = self.llm.embed(texts_for_embed) if need_vector else []

        for i, chunk in enumerate(chunks):
            meta = self.metadata.extract(
                text=chunk.content,
                filename=path.name,
                category=category,
                domain=domain,
            )
            meta.update(base_meta)
            if need_vector and vectors:
                meta["embedding"] = vectors[i]

            es_id = self.es.index_chunk(
                doc_id=str(uuid.uuid4()),
                asset_id=asset.id,
                title=asset.title,
                content=chunk.content,
                category=category,
                domain=domain,
                metadata=meta,
            )

            vector_id = None
            if need_vector and vectors:
                vector_id = self.vector.upsert(
                    vector=vectors[i],
                    asset_id=asset.id,
                    chunk_id=str(uuid.uuid4()),
                    content=chunk.content,
                    metadata=meta,
                )

            record = KnowledgeChunk(
                asset_id=asset.id,
                chunk_index=chunk.index,
                heading=chunk.heading,
                content=chunk.content,
                metadata_json=meta,
                vector_id=vector_id,
                es_doc_id=es_id,
                review_status="pending",
            )
            self.db.add(record)

        asset.is_indexed = True
        self.db.commit()

    def search(
        self,
        query: str,
        category: MaterialCategory | None = None,
        domain: str | None = None,
        top_k: int = 5,
    ) -> list[SearchResult]:
        from app.services.matching_service import MatchingService

        matcher = MatchingService(self.db)
        cat = category.value if category else None

        if category == MaterialCategory.SOLUTION or (
            category is None and any(k in query for k in ("方案", "驻场", "人力", "安全", "运维"))
        ):
            assets = matcher.match_solution(query, domain or "general")
        else:
            assets = matcher.match_structured(query, domain or "general", cat or "material")

        return [
            SearchResult(
                asset_id=a.asset_id,
                title=a.title,
                category=category.value if category else "mixed",
                domain=domain or "general",
                snippet=a.chunk_text or "",
                score=a.confidence,
                metadata={"file_path": a.file_path, "match_type": a.match_type},
            )
            for a in assets[:top_k]
        ]

    def get_stats(self) -> dict:
        assets = self.db.query(MaterialAsset.category, func.count(MaterialAsset.id)).group_by(
            MaterialAsset.category
        ).all()
        chunks = self.db.query(func.count(KnowledgeChunk.id)).scalar() or 0
        pending_review = (
            self.db.query(func.count(KnowledgeChunk.id))
            .filter(KnowledgeChunk.review_status == "pending")
            .scalar()
            or 0
        )
        packages = self.db.query(func.count(HistoricalBidPackage.id)).scalar() or 0
        return {
            "assets_by_category": {c: n for c, n in assets},
            "total_chunks": chunks,
            "pending_review": pending_review,
            "historical_packages": packages,
            "search_backend": "external" if self.use_external_search else "local",
        }

    def list_chunks_for_review(self, limit: int = 20, status: str = "pending") -> list[dict]:
        rows = (
            self.db.query(KnowledgeChunk, MaterialAsset)
            .join(MaterialAsset, KnowledgeChunk.asset_id == MaterialAsset.id)
            .filter(KnowledgeChunk.review_status == status)
            .limit(limit)
            .all()
        )
        return [
            {
                "chunk_id": chunk.id,
                "asset_id": asset.id,
                "title": asset.title,
                "category": asset.category,
                "heading": chunk.heading,
                "snippet": chunk.content[:200],
                "metadata": chunk.metadata_json,
                "review_status": chunk.review_status,
            }
            for chunk, asset in rows
        ]

    def review_chunk(self, chunk_id: str, approved: bool, comment: str = "") -> dict:
        chunk = self.db.query(KnowledgeChunk).filter(KnowledgeChunk.id == chunk_id).first()
        if not chunk:
            raise ValueError("切片不存在")

        chunk.review_status = "approved" if approved else "rejected"
        review = ChunkReview(
            chunk_id=chunk_id,
            approved=approved,
            comment=comment,
        )
        self.db.add(review)
        self.db.commit()
        return {"chunk_id": chunk_id, "status": chunk.review_status}
