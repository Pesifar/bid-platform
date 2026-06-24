"""图片库：社保截图、场地照片、合同关键页等"""

from __future__ import annotations

import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.entities import MaterialAsset
from app.schemas.bid import MaterialCategory

settings = get_settings()

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
IMAGE_TYPE_KEYWORDS = {
    "social_security": ["社保", "社会保险", "参保", "缴费"],
    "site_photo": ["场地", "办公", "现场", "环境"],
    "contract_page": ["合同", "关键页", "签字", "盖章", "金额"],
    "qualification_scan": ["资质", "证书", "营业执照"],
}


class ImageLibrary:
    def __init__(self, db: Session):
        self.db = db
        self.storage_dir = Path(settings.data_dir) / "images"
        self.storage_dir.mkdir(parents=True, exist_ok=True)

    async def upload(
        self,
        file: UploadFile,
        image_type: Optional[str] = None,
        domain: str = "general",
        requires_fresh: bool = False,
    ) -> MaterialAsset:
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in IMAGE_EXT:
            raise ValueError(f"不支持的图片格式: {suffix}")

        object_name = f"{uuid.uuid4()}{suffix}"
        dest = self.storage_dir / object_name
        content = await file.read()
        dest.write_bytes(content)

        detected_type = image_type or self._detect_type(file.filename or "")
        asset = MaterialAsset(
            title=file.filename or object_name,
            category=MaterialCategory.IMAGE.value,
            domain=domain,
            file_path=str(dest.resolve()),
            object_key=object_name,
            metadata_json={
                "image_type": detected_type,
                "requires_fresh": requires_fresh,
                "uploaded_at": datetime.utcnow().isoformat(),
            },
        )
        self.db.add(asset)
        self.db.commit()
        self.db.refresh(asset)
        return asset

    def register_file(
        self,
        path: Path,
        image_type: str,
        domain: str = "general",
        requires_fresh: bool = False,
    ) -> MaterialAsset:
        if not path.exists():
            raise FileNotFoundError(path)
        dest = self.storage_dir / path.name
        if path.resolve() != dest.resolve():
            shutil.copy2(path, dest)

        asset = MaterialAsset(
            title=path.stem,
            category=MaterialCategory.IMAGE.value,
            domain=domain,
            file_path=str(dest.resolve()),
            metadata_json={
                "image_type": image_type,
                "requires_fresh": requires_fresh,
                "source": str(path),
            },
        )
        self.db.add(asset)
        self.db.commit()
        self.db.refresh(asset)
        return asset

    def list_images(
        self,
        image_type: Optional[str] = None,
        domain: Optional[str] = None,
    ) -> List[MaterialAsset]:
        q = self.db.query(MaterialAsset).filter(MaterialAsset.category == "image")
        if domain:
            q = q.filter(MaterialAsset.domain.in_([domain, "general"]))
        rows = q.order_by(MaterialAsset.created_at.desc()).all()
        if image_type:
            rows = [
                r
                for r in rows
                if (r.metadata_json or {}).get("image_type") == image_type
            ]
        return rows

    def match_for_requirement(
        self,
        title: str,
        description: str,
        domain: str = "general",
    ) -> List[MaterialAsset]:
        combined = f"{title} {description}"
        preferred_type = self._detect_type(combined)
        images = self.list_images(image_type=preferred_type, domain=domain)
        if not images:
            images = self.list_images(image_type=preferred_type, domain="general")
        if not images:
            images = self.list_images(domain=domain)
        return images[:3]

    def _detect_type(self, text: str) -> str:
        for img_type, keywords in IMAGE_TYPE_KEYWORDS.items():
            if any(kw in text for kw in keywords):
                return img_type
        return "general"
