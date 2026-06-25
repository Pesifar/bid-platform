import io
import threading

from docx import Document

from app.knowledge.parser import DocumentParser


def _docx_bytes(marker: str) -> bytes:
    doc = Document()
    doc.add_paragraph(marker)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_parse_bytes_concurrent_same_filename_isolated():
    """同名文件并发解析时各自独立，不互相覆盖（旧实现用共享 /tmp/<filename> 会串数据）。"""
    n = 16
    results: dict[int, str] = {}
    errors: dict[int, str] = {}

    def work(i: int):
        try:
            for _ in range(4):  # 加宽竞争窗口
                data = _docx_bytes(f"MARKER_{i}")
                parsed = DocumentParser().parse_bytes(data, "same_name.docx")
                results[i] = parsed.full_text
        except Exception as e:  # noqa: BLE001
            errors[i] = repr(e)

    threads = [threading.Thread(target=work, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, f"并发解析出错: {errors}"
    for i in range(n):
        assert f"MARKER_{i}" in results[i], f"第{i}个线程拿到了别人的内容: {results.get(i)!r}"


def test_parse_bytes_sanitizes_filename_with_path_separator():
    """文件名含路径分隔符/穿越时只取 basename，不写到临时目录之外。"""
    data = _docx_bytes("HELLO_WORLD")
    parsed = DocumentParser().parse_bytes(data, "../sub/dir/report.docx")
    assert "HELLO_WORLD" in parsed.full_text
    assert parsed.title == "report"
