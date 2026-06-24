# 表格 / OCR 文档解析增强 — 设计文档

- 日期：2026-06-24
- 状态：已批准（待用户复核 spec）
- 方向：补齐解析地基——读取表格、支持扫描件/图片型 PDF 的 OCR
- 适用栈：FastAPI + SQLAlchemy + python-docx + PyMuPDF + PaddleOCR(PP-StructureV3) + Docker Compose

## 1. 背景与目标

当前 `app/knowledge/parser.py`：

- `.docx` 仅读 `doc.paragraphs`，**完全忽略 `doc.tables`**；
- `.pdf` 仅 PyMuPDF `get_text()` 取文本层，**无表格结构、无 OCR**，扫描件/图片型 PDF 取空；
- 全仓库无任何 OCR。

业务影响（最严重）：真实招标文件的**评分表、资格审查表**几乎都在表格里，且很多是扫描件 / 拍照 / 图片型 PDF。当前读标（规则与 LLM 均依赖 parser 的 `full_text`）拿不到评分表，导致评分项漏抽、废标项判不出。素材入库同样丢表格与扫描件内容。

**目标**：增强共享的 `DocumentParser`，使读标链路与知识库入库链路同时受益——

1. 读取 docx/数字 PDF 的表格结构；
2. 扫描件 / 图片型 PDF / 图片走 OCR（自建 PaddleOCR 服务）拿到文本 + 表格；
3. 表格既以结构化形式保留，又线性化进 `full_text`/`sections`，下游零改动即可消费（方案 C）。

**已确认决策（来自 brainstorming）**：

- 输入形态：**很多是扫描件 / 图片型 PDF，OCR 是刚需**。
- 运行方式：**独立 OCR 服务容器**（docker-compose 加 `paddle-ocr` 服务，主应用 HTTP 调用），主镜像不装 paddle，Mac 本地零负担。
- 范围：**增强共享 `DocumentParser`**，读标 + 知识库入库同时受益。
- 表格表示：**方案 C — 结构化 + 线性化**。

## 2. 与 PaddleOCR 开源实现的对比（设计依据）

| 维度 | 自己做的 (python-docx + PyMuPDF) | PaddleOCR PP-StructureV3 |
|---|---|---|
| 数字版 docx 文本 | ✅ 快、准 | ✅（但杀鸡用牛刀） |
| docx/PDF 表格结构 | ❌ 完全丢失 | ✅ HTML（含合并单元格）/Excel |
| 扫描件 / 图片型 PDF | ❌ 取空 | ✅ OCR（PP-OCRv5） |
| 印章/公式/图表 | ❌ | ✅ |
| 版面/多栏阅读顺序 | 简单正则标题 | 版面分析 + 阅读顺序恢复 |
| 依赖体积 | 轻（已装） | 重（paddle + 模型数百 MB） |
| 速度 | 毫秒级 | CPU 每页秒级 |
| 许可证 | - | Apache-2.0 |

**结论**：PaddleOCR 解决「像素 → 结构」（扫描件、复杂表格图）。数字版 docx 不需要 OCR，`python-docx` 读 `doc.tables` 即可精确拿到；数字版 PDF 用 PyMuPDF `page.find_tables()`。因此采用**分层解析**：能用免费精确路径就用，**PaddleOCR 仅在取不到文本/扫描页时介入**，并隔离为独立服务、按需启用。

## 3. 总体架构（分层解析 + 独立 OCR 服务）

```
DocumentParser.parse_file / parse_bytes
├── .docx → python-docx：按文档顺序读 段落 + 表格（无需 OCR）
├── .pdf  → 逐页：
│         ├─ 有文本层 → PyMuPDF get_text() + page.find_tables()
│         └─ 文本极少(扫描页) → 渲染成图 → OCR 服务
└── .png/.jpg/扫描件 → OCR 服务
                          ↓
       app/knowledge/ocr_client.py  --HTTP-->  paddle-ocr 容器 (PP-StructureV3)
```

- OCR 服务属**可选基础设施**（与 ES/Qdrant 同类，归入 `start:infra`）。
- **降级**：`ocr_enabled` 且服务不可达时，记 warning、置 `ParsedDocument.ocr_available=False`、继续返回已有文本（扫描页可能为空），绝不让 parse 崩。读标结果带 `ocr_unavailable` 标记，供风险审查提示「扫描件未识别，需人工」。

## 4. OCR 服务契约

`docker/paddle-ocr/`：基于 `paddlepaddle`(CPU) + `paddleocr` 的小型 FastAPI 包装，封装 PP-StructureV3。

```
POST /ocr/parse   (multipart: file = pdf / image)
→ 200 {
    "pages": [
      { "page": 1, "blocks": [
          {"type": "text",  "text": "...", "bbox": [x0,y0,x1,y1]},
          {"type": "table", "html": "<table>…</table>",
           "rows": [["评分项","分值","说明"], ["注册资本","5","…"]],
           "bbox": [x0,y0,x1,y1]}
      ]}
    ]
  }
GET /health → {"status": "ok"}
```

服务内部把 PP-StructureV3 的 region 结果（HTML 表格 + 文本块 + 阅读顺序）归一成上述稳定契约；HTML→rows 的解析在**服务端**完成，主应用不依赖 paddle。

## 5. 数据结构（`app/knowledge/parser.py`）

```python
@dataclass
class ParsedTable:
    rows: list[list[str]]       # 行列文本
    html: str | None = None     # 原始结构（含合并单元格）
    heading: str | None = None  # 表前最近标题 / 表名
    page: int | None = None
    source: str = "docx"        # docx | pdf | ocr

@dataclass
class ParsedDocument:
    title: str
    full_text: str
    sections: list[DocumentSection] = field(default_factory=list)
    tables: list[ParsedTable] = field(default_factory=list)  # 新增
    file_type: str = "unknown"
    ocr_used: bool = False                                   # 新增
    ocr_available: bool = True                               # 新增
```

**线性化（方案 C 的另一半）**：每个表格序列化为 `单元格 | 单元格` 逐行文本，追加进 `full_text`，并作为一个 `DocumentSection`（heading = 表名 / 「表格N」）。现有 `RuleBasedTenderParser` 正则、LLM 读标、`Chunker` 切片**无需改动**即可消费表格内容；chunk metadata 增加 `is_table=True` 便于追溯。

### docx 顺序读取说明

python-docx 的 `doc.paragraphs` 与 `doc.tables` 不保留相互顺序。实现时遍历 `doc.element.body` 的子元素，按出现顺序映射为 `Paragraph` / `Table`，从而保持段落与表格的原始文档顺序。

## 6. 读标的表格精确提取（可选增强路径）

`RuleBasedTenderParser` 新增 `_extract_from_tables(tables)`：

- 识别表头列（含「分值/分数/评分」）与「评分项」列 → 每行 → `requirement(title, score)`；
- 行内含「否决/废标/必须/★」→ `is_mandatory=True`；
- 与现有「全文 XX分 正则」结果合并去重（复用 `_dedupe_requirements`）。

结构化优先、正则兜底；LLM 路径因 `full_text` 已含线性化表格而自动受益。

## 7. 缓存与配置

**缓存**：仅缓存昂贵的 OCR 结果。key = `sha256(file_bytes)`，存 `data/ocr_cache/<hash>.json`；重复 parse 命中缓存则不重打 OCR。docx / 数字 PDF 足够快，不缓存。

**配置（`config.py`，可经环境变量覆盖）**：

| 配置 | 默认 | 说明 |
|---|---|---|
| `ocr_enabled` | `True` | 总开关 |
| `ocr_service_url` | `http://localhost:8001` | 主应用调用地址（compose 内为 `http://paddle-ocr:8000`） |
| `ocr_timeout` | `120` | 单次 OCR 请求超时（秒） |
| `ocr_scanned_char_threshold` | `20` | 单页文本字符数低于此值判为扫描页 |
| `ocr_cache_dir` | `<data_dir>/ocr_cache` | OCR 结果缓存目录 |

## 8. 触点清单

- 改 `app/knowledge/parser.py`：分层解析、docx 顺序读表、PDF `find_tables` + 扫描页判定、新增数据结构与线性化。
- 新增 `app/knowledge/ocr_client.py`：HTTP 客户端，含超时 / 重试 / 缓存 / 降级。
- 改 `app/services/tender_parser.py`：新增 `_extract_from_tables`，合并进 `parse_document`。
- 改 `app/config.py`：新增 OCR 相关配置。
- 新增 `docker/paddle-ocr/`（Dockerfile + FastAPI 服务），改 `docker-compose.yml` 加 `paddle-ocr` 服务（归入 infra profile）。
- `requirements.txt`：主应用**不加** paddle；OCR 服务自带独立 requirements。

## 9. 测试策略（pytest，TDD，不打真实 paddle）

1. docx 含表格 → `tables` 有行列、`full_text` 含线性化文本、评分项被抽到。
2. 数字 PDF → `page.find_tables()` 路径产出表格。
3. 扫描页检测（文本低于阈值）→ 触发 OCR client（mock HTTP）。
4. OCR 响应 JSON → 正确解析为 `ParsedTable` 与文本块。
5. 降级：OCR 服务不可达 → 不崩、`ocr_available=False`、带标记。
6. 缓存：第二次 parse 命中缓存、不再发 HTTP。
7. 表格精确提取：评分表行 → `requirement(score / mandatory)` 正确。

## 10. 验收

- docx / 数字 PDF 的评分表能被读出并产出评分项；扫描件经 OCR 服务也能读出表格。
- `ParsedDocument.tables` 结构化可用，且 `full_text` 含线性化表格，现有读标/切片链路无改动即受益。
- OCR 服务不可达时主流程不崩、带降级标记。
- 全部 pytest 通过。

## 11. 非目标（YAGNI，本轮不做）

- 图片库公章 / 合同关键页识别。
- GPU 调优、模型微调。
- parse 接口全异步化：本轮保持同步 + 超时 + 缓存；大页数扫描件的长耗时作为已知约束，必要时复用现有 `BackgroundTasks` 模式（列为后续）。

## 12. 后续（不在本 spec）

- 接真实中文嵌入 + ANN、检索重排与混合 RRF、量化条件核验（来自上层分析的后续项，各自走 spec → plan → 实现）。
- 大文档 OCR 的异步化与进度反馈。
