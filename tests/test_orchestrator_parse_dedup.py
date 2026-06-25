import io

from docx import Document

from app.knowledge.parser import DocumentParser
from app.services.bid_orchestrator import BidOrchestrator
from app.services.tender_reader import TenderReader


def _docx_bytes(text: str) -> bytes:
    doc = Document()
    for line in text.split("\n"):
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_tender_reader_includes_full_text():
    """read() 结果应带 full_text，供下游（领域识别）复用，免再解析一次。"""
    reader = TenderReader()  # 无 LLM key → 走规则解析
    data = _docx_bytes("一、评分标准\n注册资本不少于5000万元 5分")
    result = reader.read(data, "t.docx")
    assert result.get("full_text"), "read() 应返回 full_text"
    assert "注册资本不少于5000万元" in result["full_text"]


def test_parse_tender_parses_document_only_once(db_session, monkeypatch):
    """auto_detect_domain 时不应把同一文档解析两次。"""
    orch = BidOrchestrator(db_session)
    data = _docx_bytes("一、评分标准\n注册资本不少于5000万元 5分\n技术方案完整性 10分")
    monkeypatch.setattr(orch.fetcher, "download", lambda object_key: data)

    calls = {"n": 0}
    real = DocumentParser.parse_bytes

    def counting(self, d, fn):
        calls["n"] += 1
        return real(self, d, fn)

    monkeypatch.setattr(DocumentParser, "parse_bytes", counting)

    task = orch.create_task("t.docx", "obj-key")
    orch.parse_tender(task.id, auto_detect_domain=True)

    assert calls["n"] == 1, f"文档被解析了 {calls['n']} 次，应只解析 1 次"
    # full_text 仅用于领域识别，不应持久化进 parse_result（避免 DB 膨胀）
    stored = orch._get(task.id).parse_result
    assert "full_text" not in stored
