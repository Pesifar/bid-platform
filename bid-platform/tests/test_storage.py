"""上传存储应持久化到 DATA_DIR（而非易失的 /tmp）"""

import asyncio

import pytest

from app.services.storage import StorageService


class _FakeUpload:
    def __init__(self, filename: str, data: bytes):
        self.filename = filename
        self._data = data

    async def read(self) -> bytes:
        return self._data


def test_upload_persists_under_data_dir(settings_data_dir):
    svc = StorageService()
    key = asyncio.run(svc.upload(_FakeUpload("招标文件.docx", b"hello-bid")))

    # 文件必须落在配置的 data_dir 下，而不是 /tmp
    stored = settings_data_dir / "uploads" / key
    assert stored.is_file(), f"上传文件未落在 data_dir/uploads: {stored}"
    assert svc.download(key) == b"hello-bid"


def test_download_rejects_path_escape(settings_data_dir):
    svc = StorageService()
    with pytest.raises(ValueError):
        svc.download("../../etc/passwd")


def test_local_path_under_uploads(settings_data_dir):
    # 读取方（模板填充/素材入库）应通过 local_path 拿到 data_dir 下的路径
    svc = StorageService()
    p = svc.local_path("abc_招标文件.docx")
    assert p == (settings_data_dir / "uploads" / "abc_招标文件.docx").resolve()
