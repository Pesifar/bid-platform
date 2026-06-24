"""对象存储封装

本地实现：文件落在 ``DATA_DIR/uploads`` 下，从而与 Docker 持久化卷
（``VOLUME ["/app/data"]``）一致，避免容器重启后上传文件丢失。
生产环境可替换为 MinIO / S3 SDK。
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from fastapi import UploadFile

from app.config import get_settings


def _storage_dir() -> Path:
    d = Path(get_settings().data_dir) / "uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _resolve_key(object_key: str) -> Path:
    """把 object_key 映射到存储目录内的安全路径，拒绝路径穿越。"""
    base = _storage_dir().resolve()
    candidate = (base / object_key).resolve()
    if base != candidate and base not in candidate.parents:
        raise ValueError(f"非法的存储对象键: {object_key}")
    return candidate


class StorageService:
    async def upload(self, file: UploadFile) -> str:
        object_key = f"{uuid.uuid4()}_{file.filename}"
        path = _resolve_key(object_key)
        content = await file.read()
        path.write_bytes(content)
        return object_key

    def save_path(self, src: str | Path) -> str:
        """把本地已有文件纳入存储，返回 object_key。"""
        src_path = Path(src)
        object_key = f"{uuid.uuid4()}_{src_path.name}"
        shutil.copy2(src_path, _resolve_key(object_key))
        return object_key

    def download(self, object_key: str) -> bytes:
        return _resolve_key(object_key).read_bytes()

    def local_path(self, object_key: str) -> Path:
        """返回对象在本地存储中的安全路径（不保证存在）。"""
        return _resolve_key(object_key)
