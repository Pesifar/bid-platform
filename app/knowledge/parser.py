"""文档解析：Word / PDF → 纯文本 + 结构化标题"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import fitz  # PyMuPDF
from docx import Document


@dataclass
class DocumentSection:
    heading: str
    level: int
    content: str


@dataclass
class ParsedTable:
    rows: list[list[str]]
    html: str | None = None
    heading: str | None = None
    page: int | None = None
    source: str = "docx"


@dataclass
class ParsedDocument:
    title: str
    full_text: str
    sections: list[DocumentSection] = field(default_factory=list)
    tables: list[ParsedTable] = field(default_factory=list)
    file_type: str = "unknown"
    ocr_used: bool = False
    ocr_available: bool = True


def serialize_table(table: ParsedTable) -> str:
    lines = [
        " | ".join(cell.strip() for cell in row)
        for row in table.rows
        if any(c.strip() for c in row)
    ]
    return "\n".join(lines)


class DocumentParser:
    def parse_file(self, path: str | Path) -> ParsedDocument:
        path = Path(path)
        suffix = path.suffix.lower()
        if suffix in (".docx", ".doc"):
            return self._parse_docx(path)
        if suffix == ".pdf":
            return self._parse_pdf(path)
        raise ValueError(f"不支持的文件类型: {suffix}")

    def parse_bytes(self, data: bytes, filename: str) -> ParsedDocument:
        tmp = Path("/tmp") / filename
        tmp.write_bytes(data)
        try:
            return self.parse_file(tmp)
        finally:
            tmp.unlink(missing_ok=True)

    def _parse_docx(self, path: Path) -> ParsedDocument:
        doc = Document(str(path))
        paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        full_text = "\n".join(paragraphs)

        sections: list[DocumentSection] = []
        current_heading = "正文"
        current_level = 1
        buffer: list[str] = []

        heading_re = re.compile(r"^(\d+(\.\d+)*|[一二三四五六七八九十]+)[\s、.．]")

        for para in paragraphs:
            if heading_re.match(para) and len(para) < 80:
                if buffer:
                    sections.append(
                        DocumentSection(
                            heading=current_heading,
                            level=current_level,
                            content="\n".join(buffer),
                        )
                    )
                    buffer = []
                current_heading = para
                current_level = para.count(".") + 1 if "." in para[:6] else 1
            else:
                buffer.append(para)

        if buffer:
            sections.append(
                DocumentSection(
                    heading=current_heading,
                    level=current_level,
                    content="\n".join(buffer),
                )
            )

        return ParsedDocument(
            title=path.stem,
            full_text=full_text,
            sections=sections,
            file_type="docx",
        )

    def _parse_pdf(self, path: Path) -> ParsedDocument:
        text_parts: list[str] = []
        with fitz.open(str(path)) as pdf:
            for page in pdf:
                text_parts.append(page.get_text())
        full_text = "\n".join(text_parts)
        return ParsedDocument(
            title=path.stem,
            full_text=full_text,
            sections=[DocumentSection(heading="全文", level=1, content=full_text)],
            file_type="pdf",
        )
