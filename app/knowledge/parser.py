"""文档解析：Word / PDF → 纯文本 + 结构化标题"""

from __future__ import annotations

import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import fitz  # PyMuPDF
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.config import get_settings

settings = get_settings()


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
            return self._finalize_pdf_with_ocr(self._parse_pdf(path), path)
        if suffix in (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"):
            return self._parse_image(path)
        raise ValueError(f"不支持的文件类型: {suffix}")

    def parse_bytes(self, data: bytes, filename: str) -> ParsedDocument:
        # 每次调用一个独立临时目录，避免同名文件并发互相覆盖；
        # 只取 basename，防止 filename 含路径分隔符/`..` 写到目录之外。
        safe_name = Path(filename).name or "upload"
        tmpdir = tempfile.mkdtemp(prefix="bidparse_")
        tmp = Path(tmpdir) / safe_name
        try:
            tmp.write_bytes(data)
            return self.parse_file(tmp)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def _iter_docx_blocks(self, doc):
        parent = doc.element.body
        for child in parent.iterchildren():
            if child.tag.endswith("}p"):
                yield "para", Paragraph(child, doc)
            elif child.tag.endswith("}tbl"):
                yield "table", Table(child, doc)

    def _docx_table_rows(self, table: Table) -> list[list[str]]:
        rows = []
        for row in table.rows:
            rows.append([cell.text.strip() for cell in row.cells])
        return rows

    def _parse_docx(self, path: Path) -> ParsedDocument:
        doc = Document(str(path))
        heading_re = re.compile(r"^(\d+(\.\d+)*|[一二三四五六七八九十]+)[\s、.．]")

        text_parts: list[str] = []
        sections: list[DocumentSection] = []
        tables: list[ParsedTable] = []
        current_heading = "正文"
        current_level = 1
        buffer: list[str] = []
        last_heading = "正文"
        table_no = 0

        def flush_buffer():
            nonlocal buffer
            if buffer:
                sections.append(
                    DocumentSection(
                        heading=current_heading, level=current_level, content="\n".join(buffer)
                    )
                )
                buffer = []

        for kind, block in self._iter_docx_blocks(doc):
            if kind == "para":
                para = block.text.strip()
                if not para:
                    continue
                text_parts.append(para)
                if heading_re.match(para) and len(para) < 80:
                    flush_buffer()
                    current_heading = para
                    last_heading = para
                    current_level = para.count(".") + 1 if "." in para[:6] else 1
                else:
                    buffer.append(para)
            else:  # table
                rows = self._docx_table_rows(block)
                if not rows:
                    continue
                table_no += 1
                ptable = ParsedTable(
                    rows=rows, heading=last_heading or f"表格{table_no}", source="docx"
                )
                tables.append(ptable)
                serialized = serialize_table(ptable)
                text_parts.append(serialized)
                sections.append(
                    DocumentSection(
                        heading=ptable.heading or f"表格{table_no}",
                        level=current_level,
                        content=serialized,
                    )
                )

        flush_buffer()

        return ParsedDocument(
            title=path.stem,
            full_text="\n".join(text_parts),
            sections=sections,
            tables=tables,
            file_type="docx",
        )

    def _page_is_scanned(self, page_text: str) -> bool:
        return len(page_text.strip()) < settings.ocr_scanned_char_threshold

    def _extract_pdf_tables(self, page, page_no: int) -> list[ParsedTable]:
        tables: list[ParsedTable] = []
        try:
            finder = page.find_tables()
        except Exception:
            return tables
        for tbl in getattr(finder, "tables", []) or []:
            try:
                rows = [[(c or "").strip() for c in row] for row in tbl.extract()]
            except Exception:
                continue
            if rows:
                tables.append(ParsedTable(rows=rows, source="pdf", page=page_no))
        return tables

    def _parse_pdf(self, path: Path) -> ParsedDocument:
        text_parts: list[str] = []
        sections: list[DocumentSection] = []
        tables: list[ParsedTable] = []
        scanned_pages: list[int] = []

        with fitz.open(str(path)) as pdf:
            for i, page in enumerate(pdf, start=1):
                page_text = page.get_text()
                if self._page_is_scanned(page_text):
                    scanned_pages.append(i)
                    continue
                text_parts.append(page_text)
                for ptable in self._extract_pdf_tables(page, i):
                    tables.append(ptable)
                    serialized = serialize_table(ptable)
                    text_parts.append(serialized)
                    sections.append(
                        DocumentSection(heading=f"表格(p{i})", level=1, content=serialized)
                    )

        full_text = "\n".join(text_parts)
        if not sections:
            sections = [DocumentSection(heading="全文", level=1, content=full_text)]

        doc = ParsedDocument(
            title=path.stem,
            full_text=full_text,
            sections=sections,
            tables=tables,
            file_type="pdf",
        )
        # Task 5 会读取此属性决定是否调 OCR
        doc._scanned_pages = scanned_pages  # type: ignore[attr-defined]
        doc._source_path = str(path)  # type: ignore[attr-defined]
        return doc

    def _finalize_pdf_with_ocr(self, doc: ParsedDocument, path: Path) -> ParsedDocument:
        scanned = getattr(doc, "_scanned_pages", [])
        if not scanned:
            return doc
        from app.knowledge.ocr_client import OCRClient

        result = OCRClient().parse(path.read_bytes(), path.name)
        doc.ocr_used = result.available
        doc.ocr_available = result.available
        if not result.available:
            return doc
        if result.text:
            doc.full_text = (doc.full_text + "\n" + result.text).strip()
            doc.sections.append(
                DocumentSection(heading="OCR识别内容", level=1, content=result.text)
            )
        for t in result.tables:
            doc.tables.append(t)
            serialized = serialize_table(t)
            doc.full_text += "\n" + serialized
            doc.sections.append(
                DocumentSection(heading="表格(OCR)", level=1, content=serialized)
            )
        return doc

    def _parse_image(self, path: Path) -> ParsedDocument:
        from app.knowledge.ocr_client import OCRClient

        result = OCRClient().parse(path.read_bytes(), path.name)
        sections = []
        if result.text:
            sections.append(DocumentSection(heading="全文", level=1, content=result.text))
        for t in result.tables:
            sections.append(
                DocumentSection(heading="表格(OCR)", level=1, content=serialize_table(t))
            )
        text = result.text + "\n" + "\n".join(serialize_table(t) for t in result.tables)
        return ParsedDocument(
            title=path.stem,
            full_text=text.strip(),
            sections=sections,
            tables=list(result.tables),
            file_type="image",
            ocr_used=result.available,
            ocr_available=result.available,
        )
