"""素材上传服务"""

from __future__ import annotations

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.models.entities import MaterialAsset
from app.schemas.bid import MaterialResponse
from app.services.knowledge_pipeline import KnowledgePipeline
from app.services.storage import StorageService


class MaterialService:
    def __init__(self, db: Session):
        self.db = db
        self.storage = StorageService()

    async def upload(self, category: str, domain: str, file: UploadFile) -> MaterialResponse:
        object_key = await self.storage.upload(file)
        asset = MaterialAsset(
            title=file.filename or "untitled",
            category=category,
            domain=domain,
            file_path=object_key,
            object_key=object_key,
        )
        self.db.add(asset)
        self.db.commit()
        self.db.refresh(asset)

        # 触发单文件入库（可改为异步）
        pipeline = KnowledgePipeline(self.db)
        from app.services.storage import StorageService

        local_path = StorageService().local_path(object_key)
        if local_path.exists():
            pipeline._ingest_single_file(local_path, category, domain)  # noqa: SLF001

        return MaterialResponse(
            id=asset.id,
            title=asset.title,
            category=asset.category,
            domain=asset.domain,
            file_path=asset.file_path,
            created_at=asset.created_at,
        )

    def list_materials(self, category: str | None = None, domain: str | None = None):
        q = self.db.query(MaterialAsset)
        if category:
            q = q.filter(MaterialAsset.category == category)
        if domain:
            q = q.filter(MaterialAsset.domain == domain)
        rows = q.order_by(MaterialAsset.created_at.desc()).all()
        return [
            MaterialResponse(
                id=r.id,
                title=r.title,
                category=r.category,
                domain=r.domain,
                file_path=r.file_path,
                created_at=r.created_at,
            )
            for r in rows
        ]
