# 表格 / OCR 文档解析增强 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让共享的 `DocumentParser` 读取表格、并对扫描件/图片型 PDF 走独立 PaddleOCR 服务，使读标与知识库入库同时拿到表格与扫描件内容。

**Architecture:** 分层解析——docx 用 python-docx 顺序读段落+表格；数字 PDF 用 PyMuPDF `find_tables`；扫描页/图片渲染后调独立 `paddle-ocr` 容器（PP-StructureV3）。表格既结构化保留（`ParsedDocument.tables`），又线性化进 `full_text`/`sections`（方案 C），下游零改动即受益；读标额外用结构化行做精确评分项提取。

**Tech Stack:** FastAPI、SQLAlchemy、python-docx 1.2.0、PyMuPDF 1.27、httpx 0.28、PaddleOCR PP-StructureV3（独立服务）、pytest、Docker Compose。

## Global Constraints

- 主应用 `requirements.txt` **不得**加入 `paddlepaddle`/`paddleocr`；OCR 重依赖只存在于 `docker/paddle-ocr/` 独立服务。
- 埋点/OCR 失败绝不影响主流程：OCR 不可达时降级、置 `ocr_available=False`、不抛异常。
- 仅缓存 OCR 结果，key=`sha256(file_bytes)`，存 `<data_dir>/ocr_cache/<hash>.json`。
- 测试不打真实 paddle、不发真实网络：用 monkeypatch mock `httpx` 与 PyMuPDF 的 `find_tables`。
- 遵循现有测试夹具：`db_session`、`settings_data_dir`、`tmp_path`（见 `tests/conftest.py`）。
- 配置默认值（verbatim）：`ocr_enabled=True`、`ocr_service_url="http://localhost:8001"`、`ocr_timeout=120`、`ocr_scanned_char_threshold=20`、compose 内服务名 `paddle-ocr`、容器内端口 `8000`、宿主映射 `8001`。

---

### Task 1: OCR 配置项

**Files:**
- Modify: `app/config.py:51-56`（业务配置块内追加）
- Test: `tests/test_ocr_config.py`

**Interfaces:**
- Produces: `settings.ocr_enabled: bool`、`settings.ocr_service_url: str`、`settings.ocr_timeout: int`、`settings.ocr_scanned_char_threshold: int`、`settings.ocr_cache_dir: str`（property，基于 `data_dir`）。

- [ ] **Step 1: Write the failing test**

```python
# tests/test_ocr_config.py
from app.config import get_settings


def test_ocr_settings_defaults():
    s = get_settings()
    assert s.ocr_enabled is True
    assert s.ocr_service_url == "http://localhost:8001"
    assert s.ocr_timeout == 120
    assert s.ocr_scanned_char_threshold == 20
    # 缓存目录默认挂在 data_dir 下
    assert s.ocr_cache_dir.endswith("ocr_cache")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_ocr_config.py -v`
Expected: FAIL（`AttributeError: 'Settings' object has no attribute 'ocr_enabled'`）

- [ ] **Step 3: Write minimal implementation**

在 `app/config.py` 的「业务」块（`data_dir` 之后、`use_celery` 附近）追加字段，并加一个 property：

```python
    # OCR（表格/扫描件解析；重依赖隔离在独立 paddle-ocr 服务）
    ocr_enabled: bool = True
    ocr_service_url: str = "http://localhost:8001"
    ocr_timeout: int = 120
    ocr_scanned_char_threshold: int = 20
```

在 `cors_origin_list` property 下方追加：

```python
    @property
    def ocr_cache_dir(self) -> str:
        from pathlib import Path

        return str(Path(self.data_dir) / "ocr_cache")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_ocr_config.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/config.py tests/test_ocr_config.py
git commit -m "feat(ocr): 加 OCR 服务配置项与缓存目录"
```

---

### Task 2: ParsedTable 数据结构与表格线性化

**Files:**
- Modify: `app/knowledge/parser.py:13-26`（新增 dataclass 与字段）
- Test: `tests/test_parser_tables.py`

**Interfaces:**
- Produces:
  - `ParsedTable(rows: list[list[str]], html: str | None = None, heading: str | None = None, page: int | None = None, source: str = "docx")`
  - `ParsedDocument` 新增字段 `tables: list[ParsedTable] = []`、`ocr_used: bool = False`、`ocr_available: bool = True`
  - `serialize_table(table: ParsedTable) -> str`：每行 `cell | cell` 文本，行间换行。

- [ ] **Step 1: Write the failing test**

```python
# tests/test_parser_tables.py
from app.knowledge.parser import ParsedTable, serialize_table


def test_serialize_table_rows_to_pipe_lines():
    t = ParsedTable(rows=[["评分项", "分值"], ["注册资本", "5分"]])
    text = serialize_table(t)
    assert "评分项 | 分值" in text
    assert "注册资本 | 5分" in text


def test_parsed_table_defaults():
    t = ParsedTable(rows=[["a"]])
    assert t.source == "docx"
    assert t.html is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_parser_tables.py -v`
Expected: FAIL（`ImportError: cannot import name 'ParsedTable'`）

- [ ] **Step 3: Write minimal implementation**

在 `app/knowledge/parser.py` 顶部 dataclass 区（`DocumentSection` 之后）新增，并扩展 `ParsedDocument`：

```python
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
    lines = [" | ".join(cell.strip() for cell in row) for row in table.rows if any(c.strip() for c in row)]
    return "\n".join(lines)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_parser_tables.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/knowledge/parser.py tests/test_parser_tables.py
git commit -m "feat(parser): 加 ParsedTable 结构与表格线性化"
```

---

### Task 3: docx 顺序读取段落 + 表格

**Files:**
- Modify: `app/knowledge/parser.py:46-88`（重写 `_parse_docx`）
- Test: `tests/test_parser_docx_tables.py`

**Interfaces:**
- Consumes: `ParsedTable`、`serialize_table`（Task 2）。
- Produces: `_parse_docx` 产出的 `ParsedDocument.tables` 含表格行列；`full_text` 含线性化表格文本；表格作为一个 `DocumentSection`（heading=表前最近标题或 `表格N`）。

- [ ] **Step 1: Write the failing test**

```python
# tests/test_parser_docx_tables.py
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_parser_docx_tables.py -v`
Expected: FAIL（`assert len(parsed.tables) == 1` → 实际 0，旧 `_parse_docx` 不读表格）

- [ ] **Step 3: Write minimal implementation**

重写 `app/knowledge/parser.py` 的 `_parse_docx`，按 body 子元素顺序遍历段落与表格。在 imports 区补充：

```python
from docx.table import Table
from docx.text.paragraph import Paragraph
```

替换 `_parse_docx` 为：

```python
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_parser_docx_tables.py tests/test_parser_tables.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/knowledge/parser.py tests/test_parser_docx_tables.py
git commit -m "feat(parser): docx 顺序读取段落与表格并线性化"
```

---

### Task 4: PDF 数字表格提取 + 扫描页判定

**Files:**
- Modify: `app/knowledge/parser.py:90-101`（重写 `_parse_pdf`，拆出可测纯函数）
- Test: `tests/test_parser_pdf_tables.py`

**Interfaces:**
- Consumes: `ParsedTable`、`serialize_table`（Task 2）。
- Produces:
  - `_page_is_scanned(page_text: str) -> bool`：`len(page_text.strip()) < settings.ocr_scanned_char_threshold`。
  - `_extract_pdf_tables(page, page_no: int) -> list[ParsedTable]`：调用 `page.find_tables()`，每个 table `.extract()` 转 `ParsedTable(source="pdf", page=page_no)`。
  - `_parse_pdf` 把数字页文本+表格并入 `ParsedDocument`，扫描页收集到 `scanned_pages` 待 Task 5 接 OCR。

- [ ] **Step 1: Write the failing test**

```python
# tests/test_parser_pdf_tables.py
from app.knowledge.parser import DocumentParser, ParsedTable


def test_page_is_scanned_threshold():
    parser = DocumentParser()
    assert parser._page_is_scanned("") is True
    assert parser._page_is_scanned("少量") is True
    assert parser._page_is_scanned("这是一段足够长的正文内容用于判定非扫描页面状态") is False


def test_extract_pdf_tables_maps_find_tables(monkeypatch):
    parser = DocumentParser()

    class FakeTable:
        def extract(self):
            return [["评分项", "分值"], ["业绩", "8分"]]

    class FakeFinder:
        tables = [FakeTable()]

    class FakePage:
        def find_tables(self):
            return FakeFinder()

    tables = parser._extract_pdf_tables(FakePage(), page_no=1)
    assert len(tables) == 1
    assert isinstance(tables[0], ParsedTable)
    assert tables[0].rows[1] == ["业绩", "8分"]
    assert tables[0].source == "pdf"
    assert tables[0].page == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_parser_pdf_tables.py -v`
Expected: FAIL（`AttributeError: 'DocumentParser' object has no attribute '_page_is_scanned'`）

- [ ] **Step 3: Write minimal implementation**

在 `app/knowledge/parser.py` 顶部补 `from app.config import get_settings` 与 `settings = get_settings()`（若无）。重写 `_parse_pdf` 并新增两个方法：

```python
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_parser_pdf_tables.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/knowledge/parser.py tests/test_parser_pdf_tables.py
git commit -m "feat(parser): PDF 数字表格提取与扫描页判定"
```

---

### Task 5: OCR 客户端（HTTP + 缓存 + 降级）并接入解析

**Files:**
- Create: `app/knowledge/ocr_client.py`
- Modify: `app/knowledge/parser.py`（`_parse_pdf` 扫描页与图片走 OCR；新增图片入口）
- Test: `tests/test_ocr_client.py`

**Interfaces:**
- Consumes: `settings.ocr_*`（Task 1）、`ParsedTable`/`ParsedDocument`（Task 2）。
- Produces:
  - `OCRResult(text: str, tables: list[ParsedTable], available: bool)`
  - `OCRClient(settings=None)` 带方法 `parse(file_bytes: bytes, filename: str) -> OCRResult`：先查 `sha256` 缓存，未命中则 `httpx.post(f"{url}/ocr/parse")`，解析契约 JSON 为 `OCRResult` 并写缓存；网络异常→返回 `OCRResult("", [], available=False)`，不抛。
  - 解析后表格 `source="ocr"`。

- [ ] **Step 1: Write the failing test**

```python
# tests/test_ocr_client.py
import json

import pytest

from app.knowledge.ocr_client import OCRClient, OCRResult


SAMPLE = {
    "pages": [
        {
            "page": 1,
            "blocks": [
                {"type": "text", "text": "招标公告正文"},
                {"type": "table", "html": "<table></table>",
                 "rows": [["评分项", "分值"], ["业绩", "8分"]]},
            ],
        }
    ]
}


class FakeResp:
    status_code = 200

    def json(self):
        return SAMPLE

    def raise_for_status(self):
        pass


def test_ocr_client_parses_contract(monkeypatch, tmp_path):
    calls = {"n": 0}

    def fake_post(url, files=None, timeout=None):
        calls["n"] += 1
        return FakeResp()

    monkeypatch.setattr("app.knowledge.ocr_client.httpx.post", fake_post)
    client = OCRClient(cache_dir=str(tmp_path))

    res = client.parse(b"PDFBYTES", "scan.pdf")
    assert isinstance(res, OCRResult)
    assert res.available is True
    assert "招标公告正文" in res.text
    assert res.tables[0].rows[1] == ["业绩", "8分"]
    assert res.tables[0].source == "ocr"

    # 第二次命中缓存，不再发请求
    client.parse(b"PDFBYTES", "scan.pdf")
    assert calls["n"] == 1


def test_ocr_client_degrades_on_network_error(monkeypatch, tmp_path):
    def boom(url, files=None, timeout=None):
        raise RuntimeError("connection refused")

    monkeypatch.setattr("app.knowledge.ocr_client.httpx.post", boom)
    client = OCRClient(cache_dir=str(tmp_path))

    res = client.parse(b"X", "scan.pdf")
    assert res.available is False
    assert res.text == ""
    assert res.tables == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_ocr_client.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'app.knowledge.ocr_client'`）

- [ ] **Step 3: Write minimal implementation**

```python
# app/knowledge/ocr_client.py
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
```

接入 `parser.py`：在 imports 后定义按需获取客户端，并改 `_parse_pdf` 收尾 + 新增图片入口。在 `parse_file` 的类型分发中加入图片后缀：

```python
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
```

新增方法：

```python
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
```

> 注意：`ocr_client.py` 从 `parser.py` import `ParsedTable`，而 `parser.py` 仅在方法内部（函数体）import `OCRClient`，避免循环导入。

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_ocr_client.py tests/test_parser_docx_tables.py tests/test_parser_pdf_tables.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/knowledge/ocr_client.py app/knowledge/parser.py tests/test_ocr_client.py
git commit -m "feat(ocr): OCR 客户端含缓存降级并接入 PDF/图片解析"
```

---

### Task 6: 读标按表格精确提取评分项

**Files:**
- Modify: `app/services/tender_parser.py:58-95`（`parse_document` 接入）+ 新增 `_extract_from_tables`
- Test: `tests/test_tender_table_extract.py`

**Interfaces:**
- Consumes: `ParsedDocument.tables`（`ParsedTable`，Task 2-5）；复用 `_make_req`、`_dedupe_requirements`、`_normalize_section`、`_detect_line_section`。
- Produces: `RuleBasedTenderParser._extract_from_tables(tables: list[ParsedTable]) -> list[dict]`，产出含 `score`/`is_mandatory` 的 requirement dict，并入 `parse_document` 的 requirements。

- [ ] **Step 1: Write the failing test**

```python
# tests/test_tender_table_extract.py
from app.knowledge.parser import ParsedTable
from app.services.tender_parser import RuleBasedTenderParser


def test_extract_from_tables_reads_score_and_mandatory():
    parser = RuleBasedTenderParser()
    table = ParsedTable(
        rows=[
            ["评分项", "分值", "说明"],
            ["近三年类似项目业绩", "8", "提供合同"],
            ["未提供营业执照", "0", "否决项"],
        ]
    )
    reqs = parser._extract_from_tables([table])

    titles = {r["title"]: r for r in reqs}
    assert "近三年类似项目业绩" in titles
    assert titles["近三年类似项目业绩"]["score"] == 8.0
    # 含「否决」→ 标记 mandatory
    assert titles["未提供营业执照"]["is_mandatory"] is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_tender_table_extract.py -v`
Expected: FAIL（`AttributeError: ... has no attribute '_extract_from_tables'`）

- [ ] **Step 3: Write minimal implementation**

在 `app/services/tender_parser.py` 顶部 import：

```python
from app.knowledge.parser import DocumentParser, ParsedDocument, ParsedTable
```

新增方法（`_extract_scored_items` 附近）：

```python
    def _find_score_column(self, header: List[str]) -> Optional[int]:
        for idx, cell in enumerate(header):
            if any(k in cell for k in ("分值", "分数", "评分", "得分")):
                return idx
        return None

    def _extract_from_tables(self, tables: List["ParsedTable"]) -> List[dict]:
        items: List[dict] = []
        for table in tables:
            rows = table.rows
            if len(rows) < 2:
                continue
            header = rows[0]
            score_col = self._find_score_column(header)
            for row in rows[1:]:
                if not any(c.strip() for c in row):
                    continue
                title = row[0].strip()
                if not title or len(title) < 2:
                    continue
                score = None
                if score_col is not None and score_col < len(row):
                    m = re.search(r"\d+(?:\.\d+)?", row[score_col])
                    if m:
                        score = float(m.group())
                row_text = " ".join(row)
                mandatory = any(k in row_text for k in ("否决", "废标", "必须", "★", "*"))
                section = self._detect_line_section(title, "技术")
                section = self._title_section(title, section)
                items.append(
                    self._make_req(
                        title[:60], row_text, section, score, mandatory=mandatory
                    )
                )
        return items
```

在 `parse_document` 中，于 `requirements.extend(self._extract_qualification_lines(text))`（第 77 行附近）之后、`_dedupe_requirements` 之前插入：

```python
        # 5) 表格精确提取（结构化优先）
        requirements.extend(self._extract_from_tables(doc.tables))
```

> 注：`_make_req` 对 `score is None` 的项会按 `mandatory` 入参标记；表格里有分值的行 `is_mandatory` 仍会被 `_make_req` 内部逻辑置 False（与现有行为一致），mandatory 仅作用于无分值的否决项——若需让「有分值且否决」也置 mandatory，见下方说明。

为支持「有分值的否决项」也能标记，修改 `_make_req`（`tender_parser.py:213-233`）让传入的 `mandatory` 生效而非被 score 覆盖：

```python
    def _make_req(
        self,
        heading: str,
        line: str,
        section: str,
        score: Optional[float],
        mandatory: bool = False,
    ) -> dict:
        title = heading if heading not in ("全文", "正文") else line[:40]
        if score is not None:
            title = heading[:60] if heading else line[:60]

        return {
            "id": f"req-{uuid.uuid4().hex[:8]}",
            "section": self._normalize_section(section),
            "title": title,
            "description": line,
            "score": score,
            "is_mandatory": mandatory or (score is None and mandatory),
            "template_slot": None,
        }
```

（即把 `is_mandatory` 由原来的 `mandatory if score is None else False` 改为 `mandatory`，使表格否决项无论是否有分值都能标记；纯文本资格项调用处仍传 `mandatory=True`，行为不变。）

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_tender_table_extract.py -v`
Expected: PASS

- [ ] **Step 5: Run full suite to verify no regression**

Run: `pytest -q`
Expected: 全部 PASS（含既有 `test_*`）

- [ ] **Step 6: Commit**

```bash
git add app/services/tender_parser.py tests/test_tender_table_extract.py
git commit -m "feat(read): 读标按表格结构精确提取评分项与否决项"
```

---

### Task 7: PaddleOCR 独立服务 + docker-compose 接入

**Files:**
- Create: `docker/paddle-ocr/Dockerfile`
- Create: `docker/paddle-ocr/server.py`
- Create: `docker/paddle-ocr/requirements.txt`
- Modify: `docker-compose.yml`（新增 `paddle-ocr` 服务，归 `infra` profile；`app` 服务加 `OCR_SERVICE_URL` 环境变量）
- Modify: `README.md`（infra 段补一句 OCR 服务说明）

**Interfaces:**
- Produces: HTTP 服务，契约见 spec §4：`POST /ocr/parse` (multipart `file`) → `{"pages":[{"page","blocks":[{type,text|html,rows,bbox}]}]}`；`GET /health` → `{"status":"ok"}`。主应用通过 `OCR_SERVICE_URL=http://paddle-ocr:8000` 调用。

> 本任务交付独立服务，**不纳入主 pytest 套件**（不在 CI 装 paddle）。验证用 docker 构建 + curl 冒烟。

- [ ] **Step 1: 写服务依赖与服务端**

```text
# docker/paddle-ocr/requirements.txt
paddlepaddle==3.0.0
paddleocr==3.0.0
fastapi==0.137.2
uvicorn[standard]==0.49.0
python-multipart==0.0.32
```

```python
# docker/paddle-ocr/server.py
"""PaddleOCR PP-StructureV3 包装服务：文件 → 归一化结构（text/table）。"""

from __future__ import annotations

import tempfile

from fastapi import FastAPI, UploadFile, File
from paddleocr import PPStructureV3

app = FastAPI(title="paddle-ocr")
_pipeline = PPStructureV3()


@app.get("/health")
def health():
    return {"status": "ok"}


def _html_to_rows(html: str) -> list[list[str]]:
    import re

    rows: list[list[str]] = []
    for tr in re.findall(r"<tr>(.*?)</tr>", html or "", flags=re.S):
        cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, flags=re.S)
        rows.append([re.sub(r"<[^>]+>", "", c).strip() for c in cells])
    return rows


@app.post("/ocr/parse")
async def parse(file: UploadFile = File(...)):
    data = await file.read()
    with tempfile.NamedTemporaryFile(suffix="_" + (file.filename or "in"), delete=True) as tmp:
        tmp.write(data)
        tmp.flush()
        results = _pipeline.predict(tmp.name)

    pages = []
    for page_no, res in enumerate(results, start=1):
        blocks = []
        data_dict = res.json if hasattr(res, "json") else {}
        for item in data_dict.get("parsing_res_list", []) or []:
            label = item.get("block_label") or item.get("label")
            if label == "table":
                html = item.get("block_content") or item.get("html") or ""
                blocks.append({"type": "table", "html": html, "rows": _html_to_rows(html)})
            else:
                text = item.get("block_content") or item.get("text") or ""
                if text:
                    blocks.append({"type": "text", "text": text})
        pages.append({"page": page_no, "blocks": blocks})
    return {"pages": pages}
```

> PP-StructureV3 的返回字段在不同小版本略有差异；服务端 `_html_to_rows` 与字段读取做了兜底（`block_content`/`html`/`text` 多名取值）。落地时以容器内实际 `res.json` 结构为准微调，但对外契约保持不变。

```dockerfile
# docker/paddle-ocr/Dockerfile
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 libgomp1 ccache && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    -i https://www.paddlepaddle.org.cn/packages/stable/cpu/ \
    --extra-index-url https://pypi.org/simple

COPY server.py .
EXPOSE 8000
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000"]
```

- [ ] **Step 2: docker-compose 接入**

在 `docker-compose.yml` 的 `app.environment` 增加：

```yaml
      OCR_SERVICE_URL: ${OCR_SERVICE_URL:-http://paddle-ocr:8000}
      OCR_ENABLED: ${OCR_ENABLED:-true}
```

在 `services:` 下新增（与其它 infra 同级）：

```yaml
  paddle-ocr:
    profiles: [infra]
    build:
      context: ./docker/paddle-ocr
      dockerfile: Dockerfile
    container_name: bid-paddle-ocr
    ports:
      - "8001:8000"
    restart: unless-stopped
```

- [ ] **Step 3: 构建并冒烟验证**

Run:
```bash
docker compose --profile infra build paddle-ocr
docker compose --profile infra up -d paddle-ocr
sleep 5 && curl -s http://localhost:8001/health
```
Expected: `{"status":"ok"}`（首次预测会下载模型，`/ocr/parse` 首调较慢属正常）

- [ ] **Step 4: README 补充**

在 README「启动完整基础设施」段落补一句：

```markdown
> `pnpm start:infra` 会一并启动 `paddle-ocr`（PP-StructureV3）表格/扫描件识别服务（:8001）。未启动时主应用自动降级为纯文本解析（`ocr_available=false`）。
```

- [ ] **Step 5: Commit**

```bash
git add docker/paddle-ocr docker-compose.yml README.md
git commit -m "feat(ocr): 新增 PaddleOCR PP-StructureV3 独立服务与 compose 接入"
```

---

## Self-Review

**Spec coverage：**
- §3 分层解析 → Task 3（docx）、Task 4（PDF）、Task 5（OCR 接入）✅
- §4 OCR 服务契约 → Task 7（服务端实现契约）+ Task 5（客户端解析契约）✅
- §5 数据结构（ParsedTable / 新字段 / 线性化）→ Task 2、Task 3 ✅
- §6 读标表格精确提取 → Task 6 ✅
- §7 缓存与配置 → Task 1（配置）、Task 5（缓存）✅
- §8 触点清单 → 全任务覆盖 ✅
- §9 测试策略 7 条 → Task 2/3/4/5/6 的测试逐条对应 ✅
- §11 非目标（图片库公章、GPU、parse 全异步）→ 未列任务，符合 ✅

**Placeholder scan：** 无 TBD/TODO；每个代码步骤含完整代码与命令。✅

**Type consistency：** `ParsedTable(rows, html, heading, page, source)` 在 Task 2 定义，Task 3/4/5/6/7 使用一致；`OCRResult(text, tables, available)` Task 5 定义与使用一致；`serialize_table` 签名一致；`_extract_from_tables`/`_page_is_scanned`/`_extract_pdf_tables` 命名前后一致。✅

**已知风险（落地时注意）：** PP-StructureV3 返回字段随小版本变动（Task 7 已加兜底取值）；循环导入已通过「parser 内部函数 import OCRClient」规避（Task 5 注明）。
