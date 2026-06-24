# LLM / RAG 流水线性能·成本可测量性 — 设计文档

- 日期：2026-06-24
- 状态：已批准（待用户复核）
- 方向：性能 / 成本优化（先测量，再优化）
- 适用栈：FastAPI + SQLAlchemy + Alembic + OpenAI 兼容 LLM + Qdrant/ES + Celery（本地 Docker/Colima）

## 1. 背景与目标

"性能/成本"优化的靶心尚未确定。决定**先给 LLM + RAG 流水线加一层可测量性**，用真实数据找最大收益点，再决定改什么。

观察到的潜在热点（待数据验证，不预先优化）：

- `LLMService.parse_tender` 单次最多发送 `document_text[:120000]` 字符到一次 LLM 调用。
- 标书生成 `generate_modules_sync` 大概率逐章顺序调用 LLM。
- LLM 结果无缓存；`tiktoken` 已装但未接入 token 计量。

**目标**：以最小侵入、可忽略的运行开销，把"每阶段耗时 + 每次 LLM/embed 调用的 token/成本"落库，并用脚本汇总，定位瓶颈。

**非目标（YAGNI）**：本阶段不做任何性能优化本身（缓存、并发、换模型等）；不引入外部 APM；不做实时面板。

## 2. 方案选择

采用**方案 A：中心化埋点（咽喉点 + 阶段计时器）**。

- 所有 LLM 成本汇于 `LLMService.chat()/embed()` 这一咽喉点，内部各埋一次即可全量捕获。
- 编排器入口用阶段计时器拿墙钟时间。
- `contextvar` 串联一次流水线的 `run_id`，避免改函数签名。

否决：B（仅 client/中间件 monkeypatch）拿不到阶段粒度且偏黑魔法；C（OpenTelemetry/Langfuse）对本地"找瓶颈 + 轻量落库"过重。

## 3. 数据模型

新增表 `perf_event`（Alembic 迁移，纯追加写，不改现有表）。一行 = 一次阶段计时或一次 LLM/embed 调用。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | str(uuid) PK | 主键 |
| `ts` | datetime, index | 记录时间 |
| `run_id` | str(uuid), index | 一次流水线调用的关联 ID |
| `task_id` | str, nullable, index | 关联 `bid_task.id` |
| `domain` | str, nullable, index | 领域（energy/finance/general…），用于按领域归集成本 |
| `kind` | str | `stage` / `llm` / `embed` |
| `stage` | str | 阶段名：parse/score/generate/chat/embed… |
| `model` | str, nullable | LLM/embed 模型名（stage 行为空） |
| `prompt_tokens` | int, nullable | 输入 token |
| `completion_tokens` | int, nullable | 输出 token |
| `total_tokens` | int, nullable | 合计 |
| `cost_usd` | Numeric(10,6), nullable | 按价目表算；未知模型留空 |
| `duration_ms` | int | 墙钟耗时 |
| `meta` | JSON, nullable | 附加信息：chunk 数、文本长度、token_source 等 |

索引：`ts`、`run_id`、`task_id`、`domain`。

## 4. 埋点机制

新增模块 `app/perf.py`，对外仅暴露 `run_scope / track / record`（内部实现可替换，不影响调用方）。

### 4.1 run 上下文（contextvar）

```python
_run_id: ContextVar[str | None]
_task_id: ContextVar[str | None]
_domain: ContextVar[str | None]

@contextmanager
def run_scope(task_id: str | None = None, domain: str | None = None):
    # 设置 contextvar，离开时 reset
    ...
```

编排器入口（parse/score/generate 各算一次 run）包一层 `with run_scope(task_id, domain)`，内部所有埋点自动归属同一 `run_id`/`task_id`/`domain`。

### 4.2 track() — 阶段计时上下文管理器

```python
@contextmanager
def track(stage: str, kind: str = "stage", **meta):
    t0 = perf_counter()
    try:
        yield
    finally:
        record(kind=kind, stage=stage,
               duration_ms=int((perf_counter() - t0) * 1000), meta=meta)
```

- 包裹代码抛异常时：**异常照常向上传播**（不吞业务异常），但 finally 仍写一条记录。
- 用在编排器：`parse_tender` / `score_tender` / `generate`(`generate_modules_sync`) 外层。

### 4.3 record() — 唯一写库出口

- 从 contextvar 取 `run_id/task_id/domain`，组装一行 `perf_event` 插入。
- **独立短事务 + try/except 全包**：写库失败只记一条 warning 日志，绝不抛出、绝不影响主流程。
- 受 `settings.perf_tracking`（默认 True）控制；关闭时 `record/track` 为空操作（零写库）。

### 4.4 LLMService 插桩（咽喉点）

在 `chat()`/`embed()` 内包 `track(stage="chat"/"embed", kind="llm"/"embed")`，成功后把 `resp.usage`、`model`、算出的 `cost_usd` 一并 record。服务层其它代码零感知，不改变原返回值。

### 4.5 触点清单

- 新增 `app/perf.py`、`perf_event` 模型类、Alembic 迁移。
- 改 `llm_service.py`：`chat`/`embed` 各包一层（约 ±10 行）。
- 改 `bid_orchestrator.py`：3 处 `with run_scope(...)` + `with track(...)`。
- 改 `config.py`：加 `perf_tracking` 开关与价目表。

## 5. 成本计算

### 5.1 价目表（config.py，可配置）

```python
# 美元 / 1K tokens，(输入, 输出)
llm_prices: dict[str, tuple[float, float]] = {
    "gpt-4o":                 (0.0025, 0.010),
    "gpt-4o-mini":            (0.00015, 0.0006),
    "text-embedding-3-large": (0.00013, 0.0),
    # 国产兼容端点自行添加：qwen-max / deepseek-chat …
}
```

成本 = `prompt_tokens/1000*in + completion_tokens/1000*out`，用 `Decimal` 计算，存 `Numeric(10,6)`。

### 5.2 token 来源与降级（均不报错）

| 情形 | token | cost | token_source |
|---|---|---|---|
| API 返回 usage | 用 usage | 查价目表 | `usage` |
| 模型不在价目表 | 照记 | `NULL` | `usage` |
| 本地 embedder（无 Key） | tiktoken 估算 | `0` | `local` |
| 接口未返回 usage | tiktoken 估算 | 查价目表 | `estimated` |

`tiktoken` 估算用 `cl100k_base` 兜底编码。`meta.token_source` 标注来源，汇总时区分实测 vs 估算。

**原则**：成本永远"尽力而为"——算不出就记 NULL/估算并标注，绝不中断或丢记录。

## 6. 汇总脚本 `scripts/perf_report.py`

纯读脚本，不改数据，运行方式与现有 `scripts/` 一致。

```bash
python3 scripts/perf_report.py                       # 默认最近 7 天
python3 scripts/perf_report.py --days 1
python3 scripts/perf_report.py --task <task_id>
python3 scripts/perf_report.py --run <run_id>
python3 scripts/perf_report.py --since 2026-06-01 --json
```

输出分区：

1. **阶段耗时**（kind=stage）：每 stage 的 count / P50 / P95 / max。
2. **LLM/embed 调用**：每 model 的 calls / 输入·输出 token / cost / token_source 占比。
3. **成本按 stage 归集**。
4. **成本按 domain 归集**：每 domain 的 runs / cost / avg每标书 / avg耗时。
5. **Top N 最贵单次调用**。

实现：现成 SQLAlchemy 会话 + SQL 聚合，P50/P95 在 Python 算（无新依赖）。`--json` 便于"优化前后"快照对比。无数据时给"先跑一次完整流程"的提示，而非空表/报错。

## 7. 测试策略（pytest，TDD）

复用现有 pytest + 测试 DB fixture，不打真实 LLM。

1. **record/写入**：写一行且字段正确；`run_scope` 内嵌套调用共享同一 run_id/task_id/domain；两个独立 run_scope 不串。
2. **track 计时**：字段齐全、`duration_ms >= 0`；包裹代码抛错时异常照常传播且仍写记录。
3. **成本计算**：已知模型 Decimal 精确；未知模型 cost=None；本地 embedder token_source=local、cost=0；无 usage 走 estimated。
4. **埋点不影响主流程**（最关键）：注入会抛错的假 session，断言 record 吞异常只 warning；`perf_tracking=False` 时零写库。
5. **LLMService 插桩**：mock client 返回带 usage 的假响应，断言各产生一条 llm/embed 记录且原返回值不变。
6. **报表脚本**：造已知数据，断言 P50/P95、按 stage/domain 的成本汇总正确；空数据给提示。

## 8. 验收

- 跑一次完整 parse→score→generate 后，`perf_event` 有覆盖各阶段与各 LLM 调用的记录。
- `perf_report.py` 输出各阶段 P50/P95、按 stage 与 domain 的成本归集、Top 最贵调用。
- 全部 pytest 通过；`perf_tracking=False` 时无任何 perf 写库。
- 埋点失败（DB 异常）不影响主业务请求。

## 9. 后续（不在本 spec）

拿到数据后，依据瓶颈再单独立项：可能的方向为 parse 分块 map-reduce、章节生成并发、LLM 结果缓存、换更便宜模型等——每项各自走 spec → plan → 实现。
