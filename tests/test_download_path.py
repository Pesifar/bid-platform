"""章节下载路径必须限制在 task 的 outputs 目录内，拒绝路径穿越"""

import pytest

from app.services.bid_orchestrator import safe_chapter_path


def test_normal_chapter_path(tmp_path):
    path = safe_chapter_path(str(tmp_path), "task-1", "req-abc")
    expected = tmp_path / "outputs" / "task-1" / "chapters" / "chapter_req-abc.docx"
    assert path == expected


@pytest.mark.parametrize(
    "evil",
    # 注：查询参数在到达本函数前已被 Starlette URL 解码，故这里测的是解码后的值
    [
        "../../../../etc/passwd",
        "a/../../b",
        "/abs/path",
        "sub/req",
    ],
)
def test_chapter_path_rejects_traversal(tmp_path, evil):
    with pytest.raises(ValueError):
        safe_chapter_path(str(tmp_path), "task-1", evil)
