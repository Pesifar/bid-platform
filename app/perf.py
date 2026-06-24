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
