"""OCR 客户端：调独立 paddle-ocr 服务，带文件哈希缓存与降级。"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from app.config import get_settings
from app.knowledge.parser import ParsedTable

logger = logging.getLogger(__name__)


@dataclass
class OCRResult:
    text: str = ""
    tables: list[ParsedTable] = field(default_factory=list)
    available: bool = True


class OCRClient:
    def __init__(self, settings=None, cache_dir: str | None = None):
        self.settings = settings or get_settings()
        self.cache_dir = Path(cache_dir or self.settings.ocr_cache_dir)

    def parse(self, file_bytes: bytes, filename: str) -> OCRResult:
        if not self.settings.ocr_enabled:
            return OCRResult(available=False)

        digest = hashlib.sha256(file_bytes).hexdigest()
        cached = self._read_cache(digest)
        if cached is not None:
            return self._from_payload(cached)

        try:
            resp = httpx.post(
                f"{self.settings.ocr_service_url}/ocr/parse",
                files={"file": (filename, file_bytes)},
                timeout=self.settings.ocr_timeout,
            )
            resp.raise_for_status()
            payload = resp.json()
        except Exception:
            logger.warning("OCR 服务不可达，降级（已忽略）", exc_info=True)
            return OCRResult(available=False)

        self._write_cache(digest, payload)
        return self._from_payload(payload)

    def _from_payload(self, payload: dict) -> OCRResult:
        text_parts: list[str] = []
        tables: list[ParsedTable] = []
        for page in payload.get("pages", []):
            page_no = page.get("page")
            for block in page.get("blocks", []):
                if block.get("type") == "text":
                    if block.get("text"):
                        text_parts.append(block["text"])
                elif block.get("type") == "table":
                    rows = block.get("rows") or []
                    if rows:
                        tables.append(
                            ParsedTable(
                                rows=rows,
                                html=block.get("html"),
                                page=page_no,
                                source="ocr",
                            )
                        )
        return OCRResult(text="\n".join(text_parts), tables=tables, available=True)

    def _cache_path(self, digest: str) -> Path:
        return self.cache_dir / f"{digest}.json"

    def _read_cache(self, digest: str) -> dict | None:
        path = self._cache_path(digest)
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return None
        return None

    def _write_cache(self, digest: str, payload: dict) -> None:
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            self._cache_path(digest).write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )
        except Exception:
            logger.warning("OCR 缓存写入失败（已忽略）", exc_info=True)
