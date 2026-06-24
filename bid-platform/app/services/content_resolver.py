"""从知识库素材解析可嵌入 Word 的正文内容"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from sqlalchemy.orm import Session

from app.knowledge.parser import DocumentParser
from app.models.entities import KnowledgeChunk, MaterialAsset
from app.schemas.bid import MatchedAsset


class ContentResolver:
    """将匹配到的素材解析为 Word 可嵌入文本（不生成新内容，只抽取已有材料）"""

    def __init__(self, db: Optional[Session] = None):
        self.db = db
        self.parser = DocumentParser()

    def resolve(self, asset: MatchedAsset, max_chars: int = 6000) -> str:
        if asset.chunk_text and len(asset.chunk_text) > 80:
            return asset.chunk_text[:max_chars]

        if asset.file_path and Path(asset.file_path).exists():
            try:
                parsed = self.parser.parse_file(asset.file_path)
                return parsed.full_text[:max_chars]
            except Exception:
                pass

        if self.db and asset.asset_id:
            chunk = (
                self.db.query(KnowledgeChunk)
                .filter(KnowledgeChunk.asset_id == asset.asset_id)
                .order_by(KnowledgeChunk.chunk_index)
                .first()
            )
            if chunk:
                return chunk.content[:max_chars]

            material = (
                self.db.query(MaterialAsset)
                .filter(MaterialAsset.id == asset.asset_id)
                .first()
            )
            if material and material.file_path and Path(material.file_path).exists():
                try:
                    parsed = self.parser.parse_file(material.file_path)
                    return parsed.full_text[:max_chars]
                except Exception:
                    pass

        return asset.chunk_text or ""

    def resolve_assets(self, assets: List[MatchedAsset], max_chars: int = 8000) -> str:
        parts: List[str] = []
        used = 0
        for asset in assets:
            text = self.resolve(asset, max_chars=max_chars - used)
            if not text:
                continue
            header = f"—— 来源：{asset.title} ——"
            block = f"{header}\n{text}"
            parts.append(block)
            used += len(block)
            if used >= max_chars:
                break
        return "\n\n".join(parts)
