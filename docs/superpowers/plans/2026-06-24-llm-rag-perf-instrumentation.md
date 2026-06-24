# LLM / RAG 性能·成本可测量性埋点 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 给 LLM + RAG 流水线加一层低侵入的可测量性，把每阶段耗时与每次 LLM/embed 调用的 token/成本落库到 `perf_event`，并用脚本汇总定位瓶颈。

**Architecture:** 中心化埋点（spec 方案 A）。`app/perf.py` 暴露 `run_scope / track / record` 三个出口；用 `contextvar` 串联一次流水线的 `run_id/task_id/domain`，无需改函数签名。所有 LLM 成本汇于 `LLMService.chat()/embed()` 这一咽喉点。`record()` 用独立短事务写库，try/except 全包，绝不影响主流程。`perf_tracking` 开关默认开启，关闭时零写库。

**Tech Stack:** FastAPI + SQLAlchemy 2.0（`Mapped`/`mapped_column`）+ Alembic + pydantic-settings + tiktoken + pytest。本地 Python 3.11 venv（`.venv/`），DB 默认 SQLite。

## Global Constraints

- 不做任何性能优化本身（缓存/并发/换模型），本 spec 仅"测量"。YAGNI。
- 埋点失败（DB 异常、token 算不出）**绝不抛出、绝不中断主流程**：只记一条 warning，成本算不出就记 `NULL`/估算并在 `meta.token_source` 标注。
- `record()` 走**独立短事务**（自己的 Session），不复用调用方的 Session，不改业务返回值。
- `perf_tracking=False` 时 `record/track` 为彻底空操作（零写库）。
- 纯追加：新增 `perf_event` 表，不改任何现有表。
- 现有 20 个测试必须保持通过。新代码一律 TDD（先红后绿）。
- SQLAlchemy 模型沿用现有风格：`Mapped[...] = mapped_column(...)`，`id` 用 `_uuid` 默认值（见 `app/models/entities.py`）。
- 所有本地 pytest 命令用 venv 解释器：`.venv/bin/python -m pytest`。

---

## File Structure

- `.gitignore` — 忽略 `.venv/`（修改）。
- `app/config.py` — 加 `perf_tracking` 开关 + `llm_prices` 价目表（修改）。
- `app/models/entities.py` — 加 `PerfEvent` 模型（修改）。
- `migrations/versions/<rev>_add_perf_event.py` — 新增 `perf_event` 表的 Alembic 迁移（新建）。
- `app/perf.py` — 埋点核心：contextvar + `run_scope` / `track` / `record` + 成本/token 助手 + `record_llm_call`（新建）。
- `app/services/llm_service.py` — `chat()`/`embed()` 咽喉点插桩（修改）。
- `app/services/bid_orchestrator.py` — `parse_tender` / `score_tender` / `generate_bid` 包 `run_scope`+`track`（修改）。
- `scripts/perf_report.py` — 汇总脚本，纯读（新建）。
- `tests/conftest.py` — 加 `perf_db` fixture，把 perf 的写库会话指向测试内存库（修改）。
- `tests/test_perf.py` — 埋点核心测试（新建）。
- `tests/test_perf_llm.py` — LLMService 插桩测试（新建）。
- `tests/test_perf_report.py` — 报表汇总测试（新建）。

---

### Task 1: 本地 pytest 环境 + 忽略 .venv

> 已由准备工作完成（`.venv` 用 Homebrew Python 3.11 建好，`pip install -r requirements-dev.txt` 完成，20 个测试全绿）。本任务把唯一遗留动作——忽略 `.venv/`——补上并固化复现步骤。

**Files:**
- Modify: `.gitignore`

**Interfaces:**
- Produces: 可用的本地测试解释器 `.venv/bin/python`；后续所有任务的 `pytest` 命令都用它。

复现步骤（如别人重建环境）：

```bash
/opt/homebrew/opt/python@3.11/bin/python3.11 -m venv .venv
.venv/bin/pip install -q -r requirements-dev.txt
.venv/bin/python -m pytest -q   # 期望全绿
```

- [ ] **Step 1: 把 `.venv/` 加入 .gitignore**

在 `.gitignore` 末尾的"测试 / 工具缓存"段落追加一行：

```gitignore
# 测试 / 工具缓存
.pytest_cache/
.venv/
```

- [ ] **Step 2: 确认 venv 未被 git 跟踪**

Run: `git status --porcelain | grep -c '\.venv'`
Expected: 输出 `0`（`.venv/` 不出现在待提交列表）

- [ ] **Step 3: 跑一次基线，确认环境可用**

Run: `.venv/bin/python -m pytest -q`
Expected: `20 passed`（外加若干无害 DeprecationWarning）

- [ ] **Step 4: Commit**

```bash
git add .gitignore
git commit -m "chore: 忽略本地 .venv，固化本地 pytest 环境"
```

---

### Task 2: 配置开关与价目表

**Files:**
- Modify: `app/config.py`
- Test: `tests/test_perf.py`

**Interfaces:**
- Produces:
  - `settings.perf_tracking: bool`（默认 `True`）
  - `settings.llm_prices: dict[str, tuple[float, float]]`（模型名 → `(输入价, 输出价)`，单位 美元/1K tokens）

- [ ] **Step 1: 写失败测试**

新建 `tests/test_perf.py`：

```python
"""LLM/RAG 埋点（app/perf.py）测试"""

from app.config import get_settings


def test_perf_settings_defaults():
    s = get_settings()
    assert s.perf_tracking is True
    # 价目表至少含默认 gpt-4o，且为 (输入, 输出) 二元组
    assert "gpt-4o" in s.llm_prices
    assert len(s.llm_prices["gpt-4o"]) == 2
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `.venv/bin/python -m pytest tests/test_perf.py::test_perf_settings_defaults -v`
Expected: FAIL，`AttributeError: 'Settings' object has no attribute 'perf_tracking'`

- [ ] **Step 3: 在 config 加字段**

在 `app/config.py` 的 `Settings` 类中，`cors_origins` 字段之后、`cors_origin_list` property 之前插入：

```python
    # 性能/成本埋点（先测量后优化）；生产可经环境变量关闭
    perf_tracking: bool = True
    # 美元 / 1K tokens，(输入, 输出)；未知模型成本留空
    llm_prices: dict[str, tuple[float, float]] = {
        "gpt-4o": (0.0025, 0.010),
        "gpt-4o-mini": (0.00015, 0.0006),
        "text-embedding-3-large": (0.00013, 0.0),
    }
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `.venv/bin/python -m pytest tests/test_perf.py::test_perf_settings_defaults -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/config.py tests/test_perf.py
git commit -m "feat(perf): 加 perf_tracking 开关与 LLM 价目表"
```

---

### Task 3: `perf_event` 模型 + Alembic 迁移

**Files:**
- Modify: `app/models/entities.py`
- Create: `migrations/versions/<rev>_add_perf_event.py`
- Test: `tests/test_perf.py`

**Interfaces:**
- Produces: `app.models.entities.PerfEvent`，表名 `perf_event`，字段：`id, ts, run_id, task_id, domain, kind, stage, model, prompt_tokens, completion_tokens, total_tokens, cost_usd, duration_ms, meta`。索引：`ts, run_id, task_id, domain`。

- [ ] **Step 1: 写失败测试**

在 `tests/test_perf.py` 末尾追加：

```python
from decimal import Decimal


def test_perf_event_model_insert(db_session):
    from app.models.entities import PerfEvent

    row = PerfEvent(
        run_id="run-1",
        task_id="task-1",
        domain="energy",
        kind="llm",
        stage="chat",
        model="gpt-4o",
        prompt_tokens=100,
        completion_tokens=20,
        total_tokens=120,
        cost_usd=Decimal("0.000450"),
        duration_ms=1234,
        meta={"token_source": "usage"},
    )
    db_session.add(row)
    db_session.commit()

    got = db_session.query(PerfEvent).one()
    assert got.id  # _uuid 自动生成
    assert got.ts is not None
    assert got.kind == "llm"
    assert got.total_tokens == 120
    assert Decimal(str(got.cost_usd)) == Decimal("0.000450")
    assert got.meta["token_source"] == "usage"
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `.venv/bin/python -m pytest tests/test_perf.py::test_perf_event_model_insert -v`
Expected: FAIL，`ImportError: cannot import name 'PerfEvent'`

- [ ] **Step 3: 加模型**

在 `app/models/entities.py` 顶部 import 行把 `Integer, Numeric` 补进来，并 import `Decimal`：

```python
from decimal import Decimal

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, Numeric, String, Text
```

在文件末尾追加：

```python
class PerfEvent(Base):
    """一行 = 一次阶段计时或一次 LLM/embed 调用（纯追加写）"""

    __tablename__ = "perf_event"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    ts: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    run_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    task_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    domain: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(16))          # stage | llm | embed
    stage: Mapped[str] = mapped_column(String(32))         # parse/score/generate/chat/embed
    model: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    prompt_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 6), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    meta: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `.venv/bin/python -m pytest tests/test_perf.py::test_perf_event_model_insert -v`
Expected: PASS

- [ ] **Step 5: 手写 Alembic 迁移**

先取当前 head 修订号确认：

Run: `.venv/bin/python -m alembic heads`
Expected: 输出 `ae6e9f8a978f (head)`

新建 `migrations/versions/b1f0perf_event01_add_perf_event.py`：

```python
"""add perf_event

Revision ID: b1f0perfevent01
Revises: ae6e9f8a978f
Create Date: 2026-06-24 20:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = 'b1f0perfevent01'
down_revision = 'ae6e9f8a978f'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'perf_event',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('ts', sa.DateTime(), nullable=False),
        sa.Column('run_id', sa.String(length=36), nullable=True),
        sa.Column('task_id', sa.String(length=36), nullable=True),
        sa.Column('domain', sa.String(length=64), nullable=True),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('stage', sa.String(length=32), nullable=False),
        sa.Column('model', sa.String(length=64), nullable=True),
        sa.Column('prompt_tokens', sa.Integer(), nullable=True),
        sa.Column('completion_tokens', sa.Integer(), nullable=True),
        sa.Column('total_tokens', sa.Integer(), nullable=True),
        sa.Column('cost_usd', sa.Numeric(precision=10, scale=6), nullable=True),
        sa.Column('duration_ms', sa.Integer(), nullable=False),
        sa.Column('meta', sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('perf_event', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_perf_event_ts'), ['ts'], unique=False)
        batch_op.create_index(batch_op.f('ix_perf_event_run_id'), ['run_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_perf_event_task_id'), ['task_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_perf_event_domain'), ['domain'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('perf_event', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_perf_event_domain'))
        batch_op.drop_index(batch_op.f('ix_perf_event_task_id'))
        batch_op.drop_index(batch_op.f('ix_perf_event_run_id'))
        batch_op.drop_index(batch_op.f('ix_perf_event_ts'))
    op.drop_table('perf_event')
```

- [ ] **Step 6: 验证迁移可上/下**

Run: `.venv/bin/python -m alembic upgrade head && .venv/bin/python -m alembic current`
Expected: `current` 显示 `b1f0perfevent01 (head)`，无报错

- [ ] **Step 7: Commit**

```bash
git add app/models/entities.py migrations/versions/b1f0perf_event01_add_perf_event.py tests/test_perf.py
git commit -m "feat(perf): 加 perf_event 模型与 Alembic 迁移"
```

---

### Task 4: 埋点核心 `app/perf.py`（run_scope / track / record）

**Files:**
- Create: `app/perf.py`
- Modify: `tests/conftest.py`
- Test: `tests/test_perf.py`

**Interfaces:**
- Produces:
  - `run_scope(task_id: str | None = None, domain: str | None = None)` — contextmanager，进入时生成新 `run_id`，离开 reset。
  - `track(stage: str, kind: str = "stage", **meta)` — contextmanager，finally 写一条 `duration_ms` 记录；异常照常向上传播。
  - `record(*, kind, stage, model=None, prompt_tokens=None, completion_tokens=None, total_tokens=None, cost_usd=None, duration_ms=0, meta=None)` — 唯一写库出口，独立短事务 + 全包 try/except，受 `settings.perf_tracking` 控制。
  - `estimate_tokens(text: str) -> int`、`compute_cost(model, prompt_tokens, completion_tokens) -> Decimal | None`、`record_llm_call(...)`（供 Task 5）。
  - 模块级 `_session_factory`（默认 `None` → 用 `app.db.SessionLocal`；测试覆盖它指向内存库）。
- Consumes: `settings.perf_tracking`、`settings.llm_prices`（Task 2）；`PerfEvent`（Task 3）。

- [ ] **Step 1: 加 `perf_db` fixture**

在 `tests/conftest.py` 末尾追加：

```python
@pytest.fixture
def perf_db(monkeypatch):
    """把 app.perf 的写库会话指向独立内存库，并返回可查询的 sessionmaker。"""
    from app.db import Base
    from app.models import entities  # noqa: F401 注册模型

    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    import app.perf as perf

    monkeypatch.setattr(perf, "_session_factory", Session)
    return Session
```

- [ ] **Step 2: 写失败测试（核心行为，一次写齐）**

在 `tests/test_perf.py` 末尾追加：

```python
import logging

import pytest


def test_record_writes_one_row_with_context(perf_db):
    import app.perf as perf

    with perf.run_scope(task_id="t-1", domain="finance"):
        perf.record(kind="stage", stage="parse", duration_ms=5)

    from app.models.entities import PerfEvent

    s = perf_db()
    rows = s.query(PerfEvent).all()
    assert len(rows) == 1
    assert rows[0].task_id == "t-1"
    assert rows[0].domain == "finance"
    assert rows[0].run_id  # 自动生成
    assert rows[0].stage == "parse"
    s.close()


def test_nested_calls_share_run_id_and_scopes_isolated(perf_db):
    import app.perf as perf
    from app.models.entities import PerfEvent

    def inner():
        perf.record(kind="stage", stage="b", duration_ms=1)

    with perf.run_scope(task_id="t-1"):
        perf.record(kind="stage", stage="a", duration_ms=1)
        inner()  # 嵌套调用应共享同一 run_id
    with perf.run_scope(task_id="t-2"):
        perf.record(kind="stage", stage="c", duration_ms=1)

    s = perf_db()
    rows = s.query(PerfEvent).order_by(PerfEvent.stage).all()
    a, b, c = rows
    assert a.run_id == b.run_id          # 同 scope 内共享
    assert a.run_id != c.run_id          # 两个独立 scope 不串
    assert a.task_id == b.task_id == "t-1"
    assert c.task_id == "t-2"
    s.close()


def test_context_resets_after_scope(perf_db):
    import app.perf as perf
    from app.models.entities import PerfEvent

    with perf.run_scope(task_id="t-1"):
        pass
    perf.record(kind="stage", stage="orphan", duration_ms=1)  # scope 外

    s = perf_db()
    row = s.query(PerfEvent).filter_by(stage="orphan").one()
    assert row.run_id is None
    assert row.task_id is None
    s.close()


def test_track_records_duration_and_propagates_exception(perf_db):
    import app.perf as perf
    from app.models.entities import PerfEvent

    with pytest.raises(ValueError):
        with perf.track(stage="boom", kind="stage"):
            raise ValueError("kaboom")

    s = perf_db()
    row = s.query(PerfEvent).filter_by(stage="boom").one()  # 异常仍写记录
    assert row.duration_ms >= 0
    s.close()


def test_record_swallows_db_errors(perf_db, monkeypatch, caplog):
    import app.perf as perf

    class _BoomSession:
        def add(self, *_):
            raise RuntimeError("db down")

        def commit(self):  # pragma: no cover
            pass

        def close(self):
            pass

    monkeypatch.setattr(perf, "_session_factory", lambda: _BoomSession())
    with caplog.at_level(logging.WARNING):
        perf.record(kind="stage", stage="x", duration_ms=1)  # 不得抛出
    assert any("perf" in r.message.lower() or r.levelno == logging.WARNING
               for r in caplog.records)


def test_perf_tracking_off_writes_nothing(perf_db, monkeypatch):
    import app.perf as perf
    from app.config import get_settings
    from app.models.entities import PerfEvent

    monkeypatch.setattr(get_settings(), "perf_tracking", False)
    perf.record(kind="stage", stage="off", duration_ms=1)

    s = perf_db()
    assert s.query(PerfEvent).count() == 0
    s.close()


def test_compute_cost_known_and_unknown_model():
    import app.perf as perf
    from decimal import Decimal

    # gpt-4o: (0.0025, 0.010)/1K → 1000*0.0025/1000 + 200*0.010/1000
    cost = perf.compute_cost("gpt-4o", 1000, 200)
    assert cost == Decimal("0.004500")
    assert perf.compute_cost("no-such-model", 1000, 200) is None
```

- [ ] **Step 3: 运行测试，确认失败**

Run: `.venv/bin/python -m pytest tests/test_perf.py -v`
Expected: 新增用例 FAIL（`ModuleNotFoundError: No module named 'app.perf'`）；Task2/3 的两条仍 PASS

- [ ] **Step 4: 写 `app/perf.py`**

新建 `app/perf.py`：

```python
"""LLM/RAG 流水线埋点：run_scope / track / record（低侵入、best-effort）

设计：所有写库经 record() 这一出口，独立短事务 + 全包 try/except，
绝不影响主流程；perf_tracking=False 时彻底空操作。
"""

from __future__ import annotations

import logging
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from time import perf_counter
from typing import Any, Optional

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

_run_id: ContextVar[Optional[str]] = ContextVar("perf_run_id", default=None)
_task_id: ContextVar[Optional[str]] = ContextVar("perf_task_id", default=None)
_domain: ContextVar[Optional[str]] = ContextVar("perf_domain", default=None)

# 测试可覆盖；默认用 app.db.SessionLocal
_session_factory = None


def _make_session():
    if _session_factory is not None:
        return _session_factory()
    from app.db import SessionLocal

    return SessionLocal()


@contextmanager
def run_scope(task_id: Optional[str] = None, domain: Optional[str] = None):
    run_token = _run_id.set(str(uuid.uuid4()))
    task_token = _task_id.set(task_id)
    domain_token = _domain.set(domain)
    try:
        yield
    finally:
        _run_id.reset(run_token)
        _task_id.reset(task_token)
        _domain.reset(domain_token)


@contextmanager
def track(stage: str, kind: str = "stage", **meta: Any):
    t0 = perf_counter()
    try:
        yield
    finally:
        # 异常照常向上传播（contextmanager 默认行为），但仍写一条记录
        record(
            kind=kind,
            stage=stage,
            duration_ms=int((perf_counter() - t0) * 1000),
            meta=meta or None,
        )


def record(
    *,
    kind: str,
    stage: str,
    model: Optional[str] = None,
    prompt_tokens: Optional[int] = None,
    completion_tokens: Optional[int] = None,
    total_tokens: Optional[int] = None,
    cost_usd: Optional[Decimal] = None,
    duration_ms: int = 0,
    meta: Optional[dict] = None,
) -> None:
    if not settings.perf_tracking:
        return
    try:
        from app.models.entities import PerfEvent

        session = _make_session()
        try:
            session.add(
                PerfEvent(
                    run_id=_run_id.get(),
                    task_id=_task_id.get(),
                    domain=_domain.get(),
                    kind=kind,
                    stage=stage,
                    model=model,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=total_tokens,
                    cost_usd=cost_usd,
                    duration_ms=duration_ms,
                    meta=meta,
                )
            )
            session.commit()
        finally:
            session.close()
    except Exception:  # noqa: BLE001 埋点绝不影响主流程
        logger.warning("perf.record 写入失败（已忽略）", exc_info=True)


def estimate_tokens(text: str) -> int:
    """tiktoken cl100k_base 兜底估算；不可用时退化为字符数/4。"""
    try:
        import tiktoken

        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text or ""))
    except Exception:  # noqa: BLE001
        return max(1, len(text or "") // 4)


def compute_cost(
    model: Optional[str],
    prompt_tokens: Optional[int],
    completion_tokens: Optional[int],
) -> Optional[Decimal]:
    prices = settings.llm_prices.get(model or "")
    if not prices or prompt_tokens is None:
        return None
    in_price, out_price = prices
    cost = Decimal(prompt_tokens) / 1000 * Decimal(str(in_price)) + Decimal(
        completion_tokens or 0
    ) / 1000 * Decimal(str(out_price))
    return cost.quantize(Decimal("0.000001"))


def record_llm_call(
    *,
    stage: str,
    kind: str,
    model: str,
    usage: Any = None,
    prompt_text: str = "",
    completion_text: str = "",
    duration_ms: int = 0,
    local: bool = False,
) -> None:
    """LLMService 咽喉点专用：按降级表算 token/cost 并 record 一条。"""
    if usage is not None:
        pt = getattr(usage, "prompt_tokens", None)
        ct = getattr(usage, "completion_tokens", None)
        tt = getattr(usage, "total_tokens", None)
        source = "usage"
    elif local:
        pt = estimate_tokens(prompt_text)
        ct = 0
        tt = pt
        source = "local"
    else:
        pt = estimate_tokens(prompt_text)
        ct = estimate_tokens(completion_text)
        tt = pt + ct
        source = "estimated"

    cost = Decimal("0") if local else compute_cost(model, pt, ct)
    record(
        kind=kind,
        stage=stage,
        model=model,
        prompt_tokens=pt,
        completion_tokens=ct,
        total_tokens=tt,
        cost_usd=cost,
        duration_ms=duration_ms,
        meta={"token_source": source},
    )
```

- [ ] **Step 5: 运行 perf 测试，确认通过**

Run: `.venv/bin/python -m pytest tests/test_perf.py -v`
Expected: 全部 PASS

- [ ] **Step 6: 跑全量回归**

Run: `.venv/bin/python -m pytest -q`
Expected: 全绿（原 20 + 新增）

- [ ] **Step 7: Commit**

```bash
git add app/perf.py tests/conftest.py tests/test_perf.py
git commit -m "feat(perf): 埋点核心 run_scope/track/record + 成本/token 助手"
```

---

### Task 5: LLMService 咽喉点插桩

**Files:**
- Modify: `app/services/llm_service.py`
- Test: `tests/test_perf_llm.py`

**Interfaces:**
- Consumes: `app.perf.record_llm_call`（Task 4）。
- Produces: 每次 `chat()` 产生一条 `kind="llm"`、每次 `embed()` 产生一条 `kind="embed"` 的 `perf_event`；原返回值不变。

- [ ] **Step 1: 写失败测试**

新建 `tests/test_perf_llm.py`：

```python
"""LLMService 咽喉点插桩测试（不打真实 LLM）"""

import types


class _FakeUsage:
    prompt_tokens = 100
    completion_tokens = 20
    total_tokens = 120


def _fake_chat_response():
    msg = types.SimpleNamespace(content='{"ok": true}')
    choice = types.SimpleNamespace(message=msg)
    return types.SimpleNamespace(choices=[choice], usage=_FakeUsage())


def test_chat_records_one_llm_event_and_returns_content(perf_db, monkeypatch):
    from app.services.llm_service import LLMService
    from app.models.entities import PerfEvent

    svc = LLMService()
    monkeypatch.setattr(
        svc.client.chat.completions, "create",
        lambda **_: _fake_chat_response(),
    )

    out = svc.chat("sys", "user")
    assert out == '{"ok": true}'  # 原返回值不变

    s = perf_db()
    rows = s.query(PerfEvent).filter_by(kind="llm").all()
    assert len(rows) == 1
    assert rows[0].stage == "chat"
    assert rows[0].prompt_tokens == 100
    assert rows[0].meta["token_source"] == "usage"
    s.close()


def test_embed_local_records_embed_event(perf_db, monkeypatch):
    from app.services.llm_service import LLMService
    from app.models.entities import PerfEvent

    svc = LLMService()
    monkeypatch.setattr(svc, "_available", False)  # 走本地 embedder 分支

    vecs = svc.embed(["hello", "world"])
    assert len(vecs) == 2  # 原返回不变

    s = perf_db()
    rows = s.query(PerfEvent).filter_by(kind="embed").all()
    assert len(rows) == 1
    assert rows[0].meta["token_source"] == "local"
    assert str(rows[0].cost_usd) in ("0", "0E-6", "0.000000")
    s.close()
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `.venv/bin/python -m pytest tests/test_perf_llm.py -v`
Expected: FAIL（断言 perf_event 行数 == 1 失败，因为还没插桩）

- [ ] **Step 3: 给 chat() 与 embed() 插桩**

在 `app/services/llm_service.py` 顶部 import 区加：

```python
from time import perf_counter

from app import perf
```

把 `chat()` 改为（保留 `@retry` 装饰器与签名）：

```python
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8))
    def chat(self, system: str, user: str, json_mode: bool = False) -> str:
        kwargs: dict[str, Any] = {
            "model": settings.llm_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.1,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        t0 = perf_counter()
        resp = self.client.chat.completions.create(**kwargs)
        duration_ms = int((perf_counter() - t0) * 1000)
        content = resp.choices[0].message.content or ""
        perf.record_llm_call(
            stage="chat",
            kind="llm",
            model=settings.llm_model,
            usage=getattr(resp, "usage", None),
            prompt_text=system + user,
            completion_text=content,
            duration_ms=duration_ms,
        )
        return content
```

把 `embed()` 改为：

```python
    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        t0 = perf_counter()
        if not self._available:
            from app.knowledge.local_embedder import get_local_embedder

            embedder = get_local_embedder(settings.embedding_dim)
            vectors = embedder.embed(texts)
            perf.record_llm_call(
                stage="embed",
                kind="embed",
                model="local",
                prompt_text="\n".join(texts),
                duration_ms=int((perf_counter() - t0) * 1000),
                local=True,
            )
            return vectors
        resp = self.client.embeddings.create(
            model=settings.embedding_model,
            input=texts,
        )
        perf.record_llm_call(
            stage="embed",
            kind="embed",
            model=settings.embedding_model,
            usage=getattr(resp, "usage", None),
            prompt_text="\n".join(texts),
            duration_ms=int((perf_counter() - t0) * 1000),
        )
        return [item.embedding for item in resp.data]
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `.venv/bin/python -m pytest tests/test_perf_llm.py -v`
Expected: PASS

- [ ] **Step 5: 回归**

Run: `.venv/bin/python -m pytest -q`
Expected: 全绿

- [ ] **Step 6: Commit**

```bash
git add app/services/llm_service.py tests/test_perf_llm.py
git commit -m "feat(perf): LLMService chat/embed 咽喉点插桩"
```

---

### Task 6: 编排器阶段计时（run_scope + track）

**Files:**
- Modify: `app/services/bid_orchestrator.py`
- Test: `tests/test_perf.py`

**Interfaces:**
- Consumes: `app.perf.run_scope` / `app.perf.track`（Task 4）。
- Produces: `parse_tender` / `score_tender` / `generate_bid` 各算一次 run，外层 `with run_scope(task_id, domain)` + `with track(stage=...)`。`parse_tender` 产生 `kind="stage", stage="parse"`，`score_tender` 产生 `stage="score"`，`generate_bid` 产生 `stage="generate"`。

- [ ] **Step 1: 写失败测试**

在 `tests/test_perf.py` 末尾追加。该测试只验证编排器把 `parse_tender` 包进了 run_scope+track（用打桩绕开真实读标/下载）：

```python
def test_parse_tender_emits_stage_event(perf_db, db_session, monkeypatch):
    import app.perf as perf
    from app.services.bid_orchestrator import BidOrchestrator
    from app.models.entities import BidTask, PerfEvent

    task = BidTask(filename="t.docx", object_key="k", status="uploaded")
    db_session.add(task)
    db_session.commit()

    orch = BidOrchestrator(db_session)
    monkeypatch.setattr(orch.fetcher, "download", lambda _key: b"bytes")
    monkeypatch.setattr(orch.reader, "read", lambda _b, _f: {"requirements": []})

    orch.parse_tender(task.id)

    s = perf_db()
    rows = s.query(PerfEvent).filter_by(kind="stage", stage="parse").all()
    assert len(rows) == 1
    assert rows[0].task_id == task.id
    assert rows[0].run_id  # run_scope 已生效
    s.close()
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `.venv/bin/python -m pytest tests/test_perf.py::test_parse_tender_emits_stage_event -v`
Expected: FAIL（无 `stage="parse"` 的记录）

- [ ] **Step 3: 包裹 `parse_tender`**

在 `app/services/bid_orchestrator.py` 顶部 import 区加 `from app import perf`。

把 `parse_tender` 方法体整体包进 run_scope+track（保留原逻辑不变）：

```python
    def parse_tender(self, task_id: str, auto_detect_domain: bool = False) -> dict:
        task = self._get(task_id)
        with perf.run_scope(task_id=task_id, domain=task.domain), perf.track(
            stage="parse"
        ):
            file_bytes = self.fetcher.download(task.object_key)
            parse_result = self.reader.read(file_bytes, task.filename)
            task.parse_result = parse_result
            task.status = BidStatus.PARSED.value
            if auto_detect_domain:
                full_text = (
                    DocumentParser().parse_bytes(file_bytes, task.filename).full_text
                )
                req_text = "\n".join(
                    r.get("description", "") for r in parse_result.get("requirements", [])
                )
                detected = self.domain_detector.detect(req_text or full_text)
                task.domain = detected["domain"]
                parse_result["detected_domain"] = detected
            self.db.commit()
            return parse_result
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `.venv/bin/python -m pytest tests/test_perf.py::test_parse_tender_emits_stage_event -v`
Expected: PASS

- [ ] **Step 5: 同样包裹 `score_tender` 与 `generate_bid`**

`score_tender`：在方法体外层加 `with perf.run_scope(task_id=task_id, domain=domain), perf.track(stage="score"):`，把原有 `task = self._get(task_id)` 起的全部逻辑缩进进去，`return result.model_dump()` 留在 with 内。

`generate_bid`（见 `bid_orchestrator.py:183`，方法末尾 `return generate_modules_sync(...)`）：把方法体外层加 `with perf.run_scope(task_id=task_id, domain=domain or task.domain), perf.track(stage="generate"):`，`return` 留在 with 内。

> 注意：保持每个方法原有的返回值与异常行为不变；`track` 的 finally 会在 `return`/异常时都写一条记录。

- [ ] **Step 6: 回归（确认未破坏现有生成/异步测试）**

Run: `.venv/bin/python -m pytest -q`
Expected: 全绿

- [ ] **Step 7: Commit**

```bash
git add app/services/bid_orchestrator.py tests/test_perf.py
git commit -m "feat(perf): 编排器 parse/score/generate 阶段计时"
```

---

### Task 7: 汇总脚本 `scripts/perf_report.py`

**Files:**
- Create: `scripts/perf_report.py`
- Test: `tests/test_perf_report.py`

**Interfaces:**
- Consumes: `PerfEvent`（Task 3）。
- Produces:
  - `build_report(events: list[dict], top_n: int = 5) -> dict` — 纯函数，输入行字典列表，输出含 `stage_latency` / `model_calls` / `cost_by_stage` / `cost_by_domain` / `top_costly` 的汇总字典。
  - `percentile(values: list[float], pct: float) -> float` — 纯函数。
  - `main()` — 读 DB → 转 dict → `build_report` → 打印；无数据时给"先跑一次完整流程"的提示。
- 行字典字段：`kind, stage, model, domain, run_id, prompt_tokens, completion_tokens, total_tokens, cost_usd, duration_ms`。

- [ ] **Step 1: 写失败测试**

新建 `tests/test_perf_report.py`：

```python
"""perf_report 汇总纯函数测试"""

from decimal import Decimal


def _ev(**kw):
    base = dict(
        kind="stage", stage="parse", model=None, domain=None, run_id="r1",
        prompt_tokens=None, completion_tokens=None, total_tokens=None,
        cost_usd=None, duration_ms=0,
    )
    base.update(kw)
    return base


def test_percentile_basic():
    from scripts.perf_report import percentile

    assert percentile([10, 20, 30, 40], 50) == 25  # 线性插值中位数
    assert percentile([5], 95) == 5
    assert percentile([], 50) == 0


def test_build_report_aggregates_latency_and_cost():
    from scripts.perf_report import build_report

    events = [
        _ev(kind="stage", stage="parse", duration_ms=100),
        _ev(kind="stage", stage="parse", duration_ms=300),
        _ev(kind="llm", stage="chat", model="gpt-4o", domain="energy",
            prompt_tokens=1000, completion_tokens=200, total_tokens=1200,
            cost_usd=Decimal("0.004500"), duration_ms=900),
    ]
    rep = build_report(events, top_n=5)

    # 阶段耗时：parse 有 2 条
    parse = next(s for s in rep["stage_latency"] if s["stage"] == "parse")
    assert parse["count"] == 2
    assert parse["max"] == 300

    # 按 model 汇总成本
    gpt = next(m for m in rep["model_calls"] if m["model"] == "gpt-4o")
    assert gpt["calls"] == 1
    assert Decimal(str(gpt["cost_usd"])) == Decimal("0.004500")

    # 按 domain 汇总成本
    energy = next(d for d in rep["cost_by_domain"] if d["domain"] == "energy")
    assert Decimal(str(energy["cost_usd"])) == Decimal("0.004500")

    # Top 最贵单次
    assert rep["top_costly"][0]["stage"] == "chat"


def test_build_report_empty():
    from scripts.perf_report import build_report

    rep = build_report([], top_n=5)
    assert rep["stage_latency"] == []
    assert rep["empty"] is True
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `.venv/bin/python -m pytest tests/test_perf_report.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'scripts.perf_report'`）

> 若报 `scripts` 不是包：脚本目录无 `__init__.py`，测试用 `from scripts.perf_report import ...` 依赖 rootdir 在 `sys.path`。pytest 默认把 rootdir 加入 `sys.path`（`rootdir` 含 `pytest.ini`），`scripts/perf_report.py` 可作为顶层模块 `scripts.perf_report` 导入需要 `scripts/__init__.py`。本步骤一并新建空的 `scripts/__init__.py`。

- [ ] **Step 3: 写脚本与纯函数**

新建空文件 `scripts/__init__.py`（内容为空）。

新建 `scripts/perf_report.py`：

```python
#!/usr/bin/env python3
"""perf_event 汇总报表（纯读，不改数据）

用法：
  python3 scripts/perf_report.py                 # 最近 7 天
  python3 scripts/perf_report.py --days 1
  python3 scripts/perf_report.py --task <task_id>
  python3 scripts/perf_report.py --run <run_id>
  python3 scripts/perf_report.py --since 2026-06-01 --json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100) * (len(ordered) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(ordered) - 1)
    frac = rank - lo
    return ordered[lo] + (ordered[hi] - ordered[lo]) * frac


def _dsum(rows, key) -> Decimal:
    total = Decimal("0")
    for r in rows:
        v = r.get(key)
        if v is not None:
            total += Decimal(str(v))
    return total


def build_report(events: list[dict], top_n: int = 5) -> dict:
    if not events:
        return {
            "empty": True,
            "stage_latency": [],
            "model_calls": [],
            "cost_by_stage": [],
            "cost_by_domain": [],
            "top_costly": [],
        }

    stage_rows = [e for e in events if e.get("kind") == "stage"]
    call_rows = [e for e in events if e.get("kind") in ("llm", "embed")]

    # 1. 阶段耗时
    by_stage = defaultdict(list)
    for e in stage_rows:
        by_stage[e["stage"]].append(e["duration_ms"])
    stage_latency = [
        {
            "stage": stage,
            "count": len(durs),
            "p50": round(percentile(durs, 50), 1),
            "p95": round(percentile(durs, 95), 1),
            "max": max(durs),
        }
        for stage, durs in sorted(by_stage.items())
    ]

    # 2. 按 model 的调用/token/cost
    by_model = defaultdict(list)
    for e in call_rows:
        by_model[e.get("model") or "?"].append(e)
    model_calls = []
    for model, rows in sorted(by_model.items()):
        sources = defaultdict(int)
        for r in rows:
            sources[(r.get("meta") or {}).get("token_source", "?")] += 1
        model_calls.append(
            {
                "model": model,
                "calls": len(rows),
                "prompt_tokens": sum(r.get("prompt_tokens") or 0 for r in rows),
                "completion_tokens": sum(r.get("completion_tokens") or 0 for r in rows),
                "cost_usd": str(_dsum(rows, "cost_usd")),
                "token_sources": dict(sources),
            }
        )

    # 3. 成本按 stage
    by_stage_cost = defaultdict(list)
    for e in call_rows:
        by_stage_cost[e["stage"]].append(e)
    cost_by_stage = [
        {"stage": s, "cost_usd": str(_dsum(rows, "cost_usd"))}
        for s, rows in sorted(by_stage_cost.items())
    ]

    # 4. 成本按 domain
    by_domain = defaultdict(list)
    for e in call_rows:
        by_domain[e.get("domain") or "?"].append(e)
    cost_by_domain = []
    for domain, rows in sorted(by_domain.items()):
        runs = {r.get("run_id") for r in rows if r.get("run_id")}
        cost = _dsum(rows, "cost_usd")
        cost_by_domain.append(
            {
                "domain": domain,
                "runs": len(runs),
                "cost_usd": str(cost),
                "avg_cost_per_run": str(cost / len(runs)) if runs else "0",
            }
        )

    # 5. Top N 最贵单次
    top_costly = sorted(
        call_rows,
        key=lambda e: Decimal(str(e.get("cost_usd") or 0)),
        reverse=True,
    )[:top_n]
    top_costly = [
        {
            "stage": e["stage"],
            "model": e.get("model"),
            "cost_usd": str(e.get("cost_usd") or 0),
            "total_tokens": e.get("total_tokens"),
        }
        for e in top_costly
    ]

    return {
        "empty": False,
        "stage_latency": stage_latency,
        "model_calls": model_calls,
        "cost_by_stage": cost_by_stage,
        "cost_by_domain": cost_by_domain,
        "top_costly": top_costly,
    }


def _load_events(args) -> list[dict]:
    from app.db import SessionLocal
    from app.models.entities import PerfEvent

    session = SessionLocal()
    try:
        q = session.query(PerfEvent)
        if args.task:
            q = q.filter(PerfEvent.task_id == args.task)
        if args.run:
            q = q.filter(PerfEvent.run_id == args.run)
        if args.since:
            q = q.filter(PerfEvent.ts >= datetime.fromisoformat(args.since))
        elif not (args.task or args.run):
            q = q.filter(PerfEvent.ts >= datetime.utcnow() - timedelta(days=args.days))
        rows = q.all()
        return [
            {
                "kind": r.kind,
                "stage": r.stage,
                "model": r.model,
                "domain": r.domain,
                "run_id": r.run_id,
                "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens,
                "total_tokens": r.total_tokens,
                "cost_usd": r.cost_usd,
                "duration_ms": r.duration_ms,
                "meta": r.meta,
            }
            for r in rows
        ]
    finally:
        session.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="perf_event 汇总报表")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--task")
    parser.add_argument("--run")
    parser.add_argument("--since")
    parser.add_argument("--top", type=int, default=5)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    events = _load_events(args)
    report = build_report(events, top_n=args.top)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    if report["empty"]:
        print("暂无 perf_event 数据。请先跑一次完整流程（parse→score→generate）后再来。")
        return

    print("== 阶段耗时（ms）==")
    for s in report["stage_latency"]:
        print(f"  {s['stage']:<10} count={s['count']:<4} p50={s['p50']:<8} "
              f"p95={s['p95']:<8} max={s['max']}")
    print("\n== LLM/embed 调用 ==")
    for m in report["model_calls"]:
        print(f"  {m['model']:<24} calls={m['calls']:<4} "
              f"in={m['prompt_tokens']:<8} out={m['completion_tokens']:<8} "
              f"cost=${m['cost_usd']} sources={m['token_sources']}")
    print("\n== 成本按 stage ==")
    for c in report["cost_by_stage"]:
        print(f"  {c['stage']:<10} ${c['cost_usd']}")
    print("\n== 成本按 domain ==")
    for d in report["cost_by_domain"]:
        print(f"  {d['domain']:<10} runs={d['runs']:<4} "
              f"cost=${d['cost_usd']} avg/run=${d['avg_cost_per_run']}")
    print("\n== Top 最贵单次调用 ==")
    for t in report["top_costly"]:
        print(f"  {t['stage']:<10} {t['model']:<24} "
              f"${t['cost_usd']} tokens={t['total_tokens']}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: 运行测试，确认通过**

Run: `.venv/bin/python -m pytest tests/test_perf_report.py -v`
Expected: PASS

- [ ] **Step 5: 烟测脚本（空库给提示而非报错）**

Run: `.venv/bin/python scripts/perf_report.py --days 1`
Expected: 打印"暂无 perf_event 数据…"提示（或已有数据时的报表），退出码 0

- [ ] **Step 6: 全量回归**

Run: `.venv/bin/python -m pytest -q`
Expected: 全绿

- [ ] **Step 7: Commit**

```bash
git add scripts/__init__.py scripts/perf_report.py tests/test_perf_report.py
git commit -m "feat(perf): perf_report 汇总脚本（阶段耗时/按 stage·domain 成本/TopN）"
```

---

## 验收（对照 spec 第 8 节）

- [ ] 跑一次完整 parse→score→generate 后，`perf_event` 有覆盖各阶段与各 LLM 调用的记录（可经 `scripts/perf_report.py` 观察）。
- [ ] `perf_report.py` 输出各阶段 P50/P95、按 stage 与 domain 的成本归集、Top 最贵调用。
- [ ] 全部 pytest 通过（`.venv/bin/python -m pytest -q`）。
- [ ] `perf_tracking=False` 时无任何 perf 写库（`test_perf_tracking_off_writes_nothing` 覆盖）。
- [ ] 埋点失败（DB 异常）不影响主业务（`test_record_swallows_db_errors` 覆盖）。

---

## Self-Review 结论

- **Spec 覆盖**：§3 数据模型→Task 3；§4.1 run_scope→Task 4；§4.2 track→Task 4；§4.3 record→Task 4；§4.4 LLM 插桩→Task 5；§4.5 触点（perf.py/模型/迁移/llm_service/orchestrator/config）→Task 2–6；§5 成本与降级→Task 4（`compute_cost`/`record_llm_call`）；§6 报表→Task 7；§7 测试 1–6→分布在各 Task 测试；§8 验收→上节清单。无遗漏。
- **Placeholder 扫描**：无 TBD/TODO；每个 code step 含完整代码与确切命令、期望输出。
- **类型一致性**：`record_llm_call` 的入参/`record` 的关键字参数/`PerfEvent` 字段三者命名一致；`build_report` 输入行字典字段与 `_load_events` 产出字段一致；`_session_factory` 在 perf.py 定义、conftest 覆盖、测试断言三处名称一致。
