from pathlib import Path

from docx import Document

from app.knowledge.parser import DocumentParser


def _make_docx(path: Path):
    doc = Document()
    doc.add_paragraph("一、评分标准")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "评分项"
    table.cell(0, 1).text = "分值"
    table.cell(1, 0).text = "注册资本不少于5000万元"
    table.cell(1, 1).text = "5分"
    doc.save(str(path))


def test_docx_table_extracted_and_linearized(tmp_path):
    p = tmp_path / "tender.docx"
    _make_docx(p)
    parsed = DocumentParser().parse_file(p)

    assert len(parsed.tables) == 1
    assert parsed.tables[0].rows[0] == ["评分项", "分值"]
    assert parsed.tables[0].rows[1] == ["注册资本不少于5000万元", "5分"]
    # 线性化进了 full_text，供 LLM/检索消费
    assert "注册资本不少于5000万元 | 5分" in parsed.full_text
    assert parsed.tables[0].source == "docx"
