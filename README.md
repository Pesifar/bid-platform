# 智能标书平台（Bid Platform）

## 快速开始（pnpm 一键）

```bash
cd bid-platform

# 一键安装：pnpm 依赖 + 构建 Docker 镜像
pnpm setup

# 一键启动：Docker 后台运行前后端（http://localhost:8000）
pnpm start
```

启动成功后会打印访问地址，例如：

```
==========================================
  智能标书平台 已后台启动
==========================================
  登录页:   http://localhost:8000/login
  前端:     http://localhost:8000
  后端 API: http://localhost:8000/api
  API 文档: http://localhost:8000/docs
  健康检查: http://localhost:8000/health
==========================================

  默认管理员: admin / admin123
```

常用命令：

```bash
pnpm stop      # 停止容器
pnpm logs      # 查看日志
pnpm restart   # 重启应用
pnpm ps        # 查看容器状态
```

本地开发（非 Docker，热更新）：

```bash
pnpm setup:local   # 本地安装 Python + 数据 + 前端构建
pnpm dev           # API :8000 + 前端 :5173
```

可选：启动完整基础设施（PostgreSQL / ES / Qdrant / Redis / MinIO）：

```bash
pnpm start:infra
```

> `pnpm start:infra` 会一并启动 `paddle-ocr`（PP-StructureV3）表格/扫描件识别服务（:8001）。未启动时主应用自动降级为纯文本解析（`ocr_available=false`）。
>
> **适用范围与降级**：数字版 docx/PDF 的表格解析由 python-docx / PyMuPDF 完成，**不依赖** OCR 服务；OCR 服务**仅**用于扫描件/图片型 PDF。`OCRClient` 对服务不可达/超时/错误一律降级（`ocr_available=false`），主流程不中断。
>
> **平台注意**：完整 PP-StructureV3 流水线构造期加载全部子模型，峰值内存 >8GB，建议宿主可用内存 **≥12GB**。此外 **PaddlePaddle 3.0.0 的 CPU 推理在 arm64（如 macOS + Colima）上存在 SIGSEGV 段错误**，真实 `/ocr/parse` 请在 **x86_64 主机**运行（可单独部署该服务并把主应用的 `OCR_SERVICE_URL` 指过去）；在 arm64 本机开发可设 `OCR_ENABLED=false` 关闭 OCR，其余功能不受影响。

| 命令 | 说明 |
|------|------|
| `pnpm setup` | 一键安装并构建 Docker 镜像 |
| `pnpm start` | `docker compose up -d --build` 后台启动 |
| `pnpm stop` | 停止并移除容器 |
| `pnpm setup:local` | 本地开发环境安装（不用 Docker） |
| `pnpm dev` | 本地开发双进程热更新 |
| `pnpm start:local` | 本地直接启动 uvicorn（需先 setup:local） |
| `pnpm start:infra` | 额外启动 ES/Qdrant 等中间件 |
| `pnpm setup:uipro` | 将 UI UX Pro Max skill 同步到 `~/.cursor/skills/` |
| `pnpm test` | 运行后端 pytest（需 Python 3.11+）|
| `pnpm test:docker` | 在运行镜像内跑测试（无需本地 Python 3.11）|

> 要求：`pnpm` 9+、`Docker` + `Docker Compose` v2  
> 首次容器启动会自动执行 `p0_setup` 初始化示例数据（`data/.initialized` 标记）

### 数据库迁移（Alembic）

Schema 变更使用 Alembic 管理（配置见 `alembic.ini` / `migrations/`）：

```bash
alembic upgrade head                      # 应用迁移到最新
alembic revision --autogenerate -m "说明"  # 模型变更后生成迁移
alembic downgrade -1                      # 回退一步
```

> 本地零配置启动仍会用 `create_all` 直接建表；`app/db.py:_migrate_sqlite` 是老库字段的兜底安全网。生产请以 `alembic upgrade head` 为准。

**UI 设计规范**：项目内置 [UI UX Pro Max](https://ui-ux-pro-max-skill.nextlevelbuilder.io/) skill（`.cursor/skills/ui-ux-pro-max/`），设计令牌见 `design-system/MASTER.md`。刷新设计系统推荐：

```bash
python3 .cursor/skills/ui-ux-pro-max/scripts/search.py "B2B SaaS enterprise dashboard" --design-system -p "智能标书平台"
```

**管理员登录**：访问 `/login`，默认账号 `admin` / `admin123`（可在 `.env` 或 `docker-compose.yml` 中修改）。未登录时自动跳转登录页，API 需携带 `Authorization: Bearer <token>`。

---

## P0 阶段：知识库基座 ✅

P0 目标：**可检索的公司素材库 + 历史标书入库 + 人工抽检**

```
盘点 → 解析 → 清洗 → 元数据标签 → 切片 → 索引（本地/ES+向量）
```

### 一键初始化（无需 Docker）

```bash
cd bid-platform
pip install -r requirements.txt
python scripts/p0_setup.py
```

将自动完成：
1. 初始化 SQLite 数据库
2. 生成示例素材（资质/方案/案例 + 3套历史标书）
3. 全量入库
4. 运行检索验证

### 启动（Docker 推荐）

```bash
pnpm setup   # 构建镜像
pnpm start   # 后台启动 → http://localhost:8000
```

### 启动（本地手动）

也可使用本地模式：

```bash
pnpm setup:local
pnpm start:local
```

手动步骤：

```bash
# 1. 初始化数据
python3 scripts/p0_setup.py

# 2. 构建前端
cd frontend && pnpm install && pnpm run build && cd ..

# 3. 启动服务（前端由 FastAPI 托管，访问 http://localhost:8000）
uvicorn app.main:app --reload --port 8000
```

### 前端开发模式（热更新）

```bash
pnpm dev
# 或手动：
# 终端 1：uvicorn app.main:app --reload --port 8000
# 终端 2：cd frontend && pnpm dev
```

### 前端页面（对标喜鹊标书）

| 页面 | 路径 | 说明 |
|------|------|------|
| 我的标书 | `/` | 任务列表、筛选、快捷入口 |
| 新建标书 | `/create` | 上传招标文件 |
| 编制工作区 | `/task/{id}?tab=` | 9 个 Tab 全流程 |
| 知识库 | `/library/knowledge` | 全部素材检索 |
| 资信库 | `/library/credit` | 资质/财务材料 |
| 产品库 | `/library/products` | 方案 + 案例 |
| 图片库 | `/images` | 图片上传与管理 |

**侧栏结构（对标喜鹊）：** 标书流程（新建 / 我的）+ 素材库（知识库 / 资信库 / 产品库 / 图片库）

**工作区 Tab：** 招文解读 · 投标大纲 · 模拟打分 · **投标评估** · **标书审查** · **证据链** · **标书查重** · **招标演变** · 生成下载

**新增 API：**
- `GET /api/bids/{id}/evaluation` — 投标评估报告
- `GET /api/bids/{id}/comprehensive-review` — 综合审查
- `GET /api/bids/{id}/duplicate-check` — 标书查重
- `GET /api/bids/{id}/evidence-chains` — 证据链
- `GET /api/bids/{id}/tender-diff` — 招标演变对比
- `GET /api/bids?status=&q=` — 任务筛选

**新增能力：**
- **Word 在线预览**：生成完成后在工作区点击「在线预览」，基于 `docx-preview` 在浏览器渲染 Word（合并稿/商务/技术/单章）
- **图片库管理**：上传、分类筛选、缩略图网格、大图预览（`GET /api/images/{id}/file`）

### 启动 API（仅后端）

```bash
uvicorn app.main:app --reload --port 8000
```

访问 http://localhost:8000/docs 查看接口。

### P0 核心 API

| 接口 | 说明 |
|------|------|
| `GET /api/knowledge/stats` | 知识库统计 |
| `POST /api/knowledge/inventory` | 盘点目录（不入库） |
| `POST /api/knowledge/ingest` | 批量入库 |
| `POST /api/knowledge/ingest-historical` | 历史标书包入库 |
| `POST /api/knowledge/search` | 混合检索 |
| `GET /api/knowledge/review/pending` | 待抽检切片 |
| `POST /api/knowledge/review/{id}` | 人工通过/驳回 |

### 数据目录结构

```
data/
├── materials/          # 资质、财务、营业执照
├── solutions/          # 人力、安全、ITO 方案
├── cases/              # 合同案例
└── historical_bids/    # 历史标书包
    └── bid-001-xxx/
        ├── 招标文件.docx
        ├── 评分表.docx
        └── 投标文件.docx
```

### 导入真实素材

将公司共享盘素材按上述结构放入 `data/`，然后：

```bash
# 自动识别目录分类
python scripts/p0_setup.py --skip-seed --data-dir /path/to/your/data

# 或调用 API
curl -X POST http://localhost:8000/api/knowledge/ingest \
  -H "Content-Type: application/json" \
  -d '{"root_path": "/path/to/data", "auto_classify": true}'
```

### 升级生产环境（可选）

```bash
docker compose up -d   # PostgreSQL + ES + Qdrant + Redis
cp .env.example .env   # 修改 SEARCH_BACKEND=auto
```

## P1 阶段：读标 + 评分预评估 ✅

P1 目标：**上传招标文件 → 自动读标 → 对照知识库预估得分 → 人工确认是否投标**

### 一键验证

```bash
# 确保 P0 知识库已初始化
python3 scripts/p0_setup.py

# P1 端到端：读标 + 评分 + 确认
python3 scripts/p1_setup.py
python3 scripts/p1_setup.py --tender data/historical_bids/bid-002-金融/招标文件.docx
```

### P1 API 流程

```
POST /api/bids/upload              → 上传招标文件
POST /api/bids/{id}/parse          → 读标（规则解析，有 LLM Key 时自动增强）
POST /api/bids/{id}/score          → 评分预评估
POST /api/bids/{id}/parse-and-score → 一键读标+评分（推荐）
GET  /api/bids/{id}/summary        → 决策摘要
POST /api/bids/{id}/confirm        → 人工确认/否决
GET  /api/scoring/{id}             → 评分明细（每项匹配素材）
```

### 读标能力

| 模式 | 条件 | 说明 |
|------|------|------|
| `rule` | 默认 | 正则+章节识别，提取评分项、资格项、保证金 |
| `llm` | 配置 `LLM_API_KEY` | GPT 深度解析，失败自动回退规则 |

### 评分逻辑

- 每项需求对照知识库混合检索（资质全文 / 方案向量 / 案例匹配）
- 支持部分得分（匹配置信度 × 分值）
- 资格/必答项未匹配 → 标记废标风险
- 输出分项得分、建议投标理由

### 启动 API 后测试

```bash
uvicorn app.main:app --reload --port 8000
```

```bash
# 上传并一键评分
curl -F "file=@data/historical_bids/bid-001-政务云/招标文件.docx" \
  http://localhost:8000/api/bids/upload

curl -X POST http://localhost:8000/api/bids/{task_id}/parse-and-score \
  -H "Content-Type: application/json" -d '{"domain":"general"}'

curl http://localhost:8000/api/bids/{task_id}/summary
```

## P2 阶段：分模块 Word 投标文件生成 ✅

P2 目标：**确认评分后 → 商务/技术分模块并行生成 Word → 合并初稿 → 下载审校**

### 一键验证

```bash
python3 scripts/p0_setup.py   # 知识库
python3 scripts/p2_setup.py     # P1+P2 全流程
```

可选参数：
```bash
python3 scripts/p2_setup.py --output-mode embed_content   # 全部嵌入内容
python3 scripts/p2_setup.py --output-mode path_reference  # 全部路径引用
```

### P2 API 流程

```
POST /api/bids/{id}/confirm          → 人工确认（解锁生成）
POST /api/bids/{id}/generate         → 分模块生成 + 合并
GET  /api/bids/{id}/output           → 查看输出文件信息
GET  /api/bids/{id}/download?file=merged     → 下载合并初稿
GET  /api/bids/{id}/download?file=business  → 下载商务模块
GET  /api/bids/{id}/download?file=technical → 下载技术模块
```

### 输出模式

| 模式 | 说明 |
|------|------|
| `hybrid`（默认） | 资质/商务列路径，方案/案例嵌入知识库原文 |
| `embed_content` | 全部嵌入已匹配素材正文 |
| `path_reference` | 全部输出素材路径，专员手动复制 |

### 生成产物

```
data/outputs/{task_id}/
├── business_draft.docx    # 商务投标文件
├── technical_draft.docx   # 技术投标文件
└── merged_draft.docx      # 合并初稿（含封面+目录占位）
```

### curl 示例

```bash
# 确认后生成
curl -X POST http://localhost:8000/api/bids/{task_id}/confirm \
  -H "Content-Type: application/json" -d '{"approved": true}'

curl -X POST http://localhost:8000/api/bids/{task_id}/generate \
  -H "Content-Type: application/json" \
  -d '{"output_mode": "hybrid"}'

# 下载合并初稿
curl -O -J "http://localhost:8000/api/bids/{task_id}/download?file=merged"
```

## P3 阶段：图片库 + 行业专项 + 证据链 + 招标模板 ✅

P3 目标：**图片嵌入、行业专项方案优先、合同证据链闭环、严格按招标模板生成**

### 一键验证

```bash
python3 scripts/p0_setup.py    # 基础素材库
python3 scripts/p3_setup.py      # P3 全功能
```

### P3 新增能力

| 能力 | 说明 |
|------|------|
| 图片库 | 社保截图、场地照片、合同关键页；支持 `requires_fresh` 标记 |
| 行业专项 | 自动识别 energy/finance/manufacturing，专项方案优先、通用 fallback |
| 证据链 | 案例类评分项自动生成 5 步闭环证明（首页/金额/岗位/签章/验收） |
| 招标模板 | `use_tender_template` 按招标文件结构填充；`use_standard_template` 用标准模板 |

### P3 API

```
GET  /api/bids/{id}/detect-domain     → 识别行业
POST /api/images/upload               → 上传图片素材
GET  /api/images/                       → 图片列表
POST /api/bids/{id}/generate          → 支持 P3 参数（见下）
```

`POST /api/bids/{id}/generate` 请求体：

```json
{
  "output_mode": "hybrid",
  "evidence_mode": "embed_pages",
  "include_images": true,
  "use_tender_template": true,
  "use_standard_template": false,
  "domain": "energy"
}
```

| 参数 | 说明 |
|------|------|
| `evidence_mode=reference` | 合同案例仅列路径与文本依据 |
| `evidence_mode=embed_pages` | 嵌入合同关键页图片 |
| `use_tender_template` | 以招标文件 Word 为结构蓝本填充 |
| `domain` | 指定行业；不填则使用任务已识别领域 |

### 数据目录（P3 扩展）

```
data/
├── images/                 # 图片库
├── solutions/
│   ├── energy/             # 能源行业专项方案
│   └── finance/            # 金融行业专项方案
└── templates/
    └── standard_bid_template.docx
```

## 平台阶段总览

| 阶段 | 状态 | 内容 |
|------|------|------|
| P0 | ✅ | 知识库基座 |
| P1 | ✅ | 读标 + 评分预评估 |
| P2 | ✅ | 分模块 Word 生成 |
| P3 | ✅ | 图片库、行业专项、证据链、招标模板 |
| P4 | ✅ | 对标喜鹊：大纲、风险审查、商务清单、以标写标、单章节 |

## P4 阶段：对标喜鹊标书优化 ✅

P4 目标：**补齐喜鹊标书核心工作流，同时坚持「匹配已有素材、不 AI 编造」原则**

### 喜鹊标书 vs 本平台

| 维度 | 喜鹊标书 AI | 本平台 |
|------|------------|--------|
| 定位 | SaaS 代写平台，阿里云 AI 合作 | 企业内部标书编制平台 |
| 正文来源 | AI 生成 + 扩写/改写/润色 | 知识库匹配嵌入，不凭空生成 |
| 工作流 | 解析 → 大纲 → AI 写正文 → 在线编辑 → 风险审查 | 解析 → 大纲 → 评分 → 确认 → 分块生成 → 审校 |
| 知识库 | 三库（知识/产品/图片） | 资质/方案/案例/图片/历史标书 |
| 特色模式 | 以标写标、施工标、商务清单 | 以标写标（历史中标匹配）、商务清单、证据链 |
| 风险审查 | 废标项、资质过期、未响应项 | 必答缺口、低置信度、无素材、总分低于合格线 |
| 在线编辑 | WPS 合作，/edit /editPro | API 优先，单章节定点补写 |

**结论**：喜鹊标书核心是 **AI 内容生成**；本平台按内部需求坚持 **素材匹配 + 人工确认**，P4 补齐的是工作流缺口（大纲、风险审查、清单、单章），而非引入无约束 AI 扩写。

### 一键验证

```bash
python3 scripts/p0_setup.py
python3 scripts/p4_setup.py
```

### P4 API

```
GET  /api/bids/{id}/outline              → 投标大纲（对标 /outline2）
GET  /api/bids/{id}/risk-review          → 废标风险审查（对标 /riskReview）
GET  /api/bids/{id}/business-checklist   → 商务资料清单
GET  /api/bids/{id}/historical-packages  → 以标写标：历史中标包列表
POST /api/bids/{id}/chapter              → 单章节定点补写（对标 /chapter）
POST /api/bids/{id}/score                → 新增 use_history_match 参数
```

评分时开启以标写标：

```json
{
  "domain": "general",
  "partial_credit": true,
  "use_history_match": true
}
```

单章节补写：

```json
{
  "requirement_id": "req-001",
  "output_mode": "hybrid",
  "custom_instruction": "突出能源行业运维经验"
}
```

> `custom_instruction` 仅用于检索加权说明，不会触发 AI 自由扩写。

## 目录说明

| 目录 | 职责 |
|------|------|
| `app/knowledge/` | 知识库基座：盘点、解析、清洗、切片、检索 |
| `app/services/` | 业务编排 |
| `scripts/p0_setup.py` | P0 一键初始化脚本 |
| `frontend/` | React 前端（对标喜鹊标书 UI 工作流） |
| `data/` | 素材与历史标书存放 |
