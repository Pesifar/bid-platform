"""模型管理 API：CRUD + 激活 + 连接测试 + token 用量统计"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.entities import ModelConfig, PerfEvent

router = APIRouter()


# ── schemas ──────────────────────────────────────────────────────────────────

class ModelConfigIn(BaseModel):
    name: str
    api_base: str
    api_key: str
    model: str
    embedding_model: Optional[str] = None
    description: Optional[str] = None


class ModelConfigOut(BaseModel):
    id: str
    name: str
    api_base: str
    api_key_masked: str
    model: str
    embedding_model: Optional[str]
    is_active: bool
    description: Optional[str]
    created_at: str
    updated_at: str


class TokenStats(BaseModel):
    model: str
    total_calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float


class ModelStatsOut(BaseModel):
    by_model: list[TokenStats]
    total_cost_usd: float
    total_tokens: int


def _mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return key[:4] + "****" + key[-4:]


def _to_out(cfg: ModelConfig) -> ModelConfigOut:
    return ModelConfigOut(
        id=cfg.id,
        name=cfg.name,
        api_base=cfg.api_base,
        api_key_masked=_mask_key(cfg.api_key),
        model=cfg.model,
        embedding_model=cfg.embedding_model,
        is_active=cfg.is_active,
        description=cfg.description,
        created_at=cfg.created_at.isoformat(),
        updated_at=cfg.updated_at.isoformat(),
    )


# ── CRUD ──────────────────────────────────────────────────────────────────────

@router.get("/", response_model=list[ModelConfigOut])
def list_configs(db: Session = Depends(get_db)):
    return [_to_out(c) for c in db.query(ModelConfig).order_by(ModelConfig.created_at).all()]


@router.post("/", response_model=ModelConfigOut, status_code=201)
def create_config(body: ModelConfigIn, db: Session = Depends(get_db)):
    cfg = ModelConfig(
        name=body.name,
        api_base=body.api_base.rstrip("/"),
        api_key=body.api_key,
        model=body.model,
        embedding_model=body.embedding_model,
        description=body.description,
        is_active=False,
    )
    db.add(cfg)
    db.commit()
    db.refresh(cfg)
    return _to_out(cfg)


@router.put("/{config_id}", response_model=ModelConfigOut)
def update_config(config_id: str, body: ModelConfigIn, db: Session = Depends(get_db)):
    cfg = db.get(ModelConfig, config_id)
    if not cfg:
        raise HTTPException(404, "配置不存在")
    cfg.name = body.name
    cfg.api_base = body.api_base.rstrip("/")
    cfg.model = body.model
    cfg.embedding_model = body.embedding_model
    cfg.description = body.description
    if body.api_key and not set(body.api_key) <= {"*"}:
        cfg.api_key = body.api_key
    db.commit()
    db.refresh(cfg)
    return _to_out(cfg)


@router.delete("/{config_id}", status_code=204)
def delete_config(config_id: str, db: Session = Depends(get_db)):
    cfg = db.get(ModelConfig, config_id)
    if not cfg:
        raise HTTPException(404, "配置不存在")
    if cfg.is_active:
        raise HTTPException(400, "请先切换到其他配置再删除当前激活配置")
    db.delete(cfg)
    db.commit()


# ── 激活 ─────────────────────────────────────────────────────────────────────

@router.post("/{config_id}/activate", response_model=ModelConfigOut)
def activate_config(config_id: str, db: Session = Depends(get_db)):
    cfg = db.get(ModelConfig, config_id)
    if not cfg:
        raise HTTPException(404, "配置不存在")
    db.query(ModelConfig).update({"is_active": False})
    cfg.is_active = True
    db.commit()
    db.refresh(cfg)

    # 热更新运行时配置（重启前生效）
    from app.config import get_settings
    s = get_settings()
    s.llm_api_base = cfg.api_base
    s.llm_api_key = cfg.api_key
    s.llm_model = cfg.model
    if cfg.embedding_model:
        s.embedding_model = cfg.embedding_model

    # 重置 LLMService 单例，使新配置立即生效
    from app import services
    if hasattr(services, "_llm_service_instance"):
        services._llm_service_instance = None

    return _to_out(cfg)


# ── 连接测试 ─────────────────────────────────────────────────────────────────

class TestResult(BaseModel):
    ok: bool
    message: str
    model_response: Optional[str] = None


@router.post("/{config_id}/test", response_model=TestResult)
def test_config(config_id: str, db: Session = Depends(get_db)):
    cfg = db.get(ModelConfig, config_id)
    if not cfg:
        raise HTTPException(404, "配置不存在")
    try:
        import httpx
        base = cfg.api_base.rstrip("/")

        # 先尝试 OpenAI 兼容格式（/chat/completions）
        # 若失败或返回 HTML，再尝试 Anthropic 原生格式（/messages）
        def try_openai() -> TestResult | None:
            url = base + "/chat/completions"
            payload = {
                "model": cfg.model,
                "messages": [{"role": "user", "content": "回复 OK"}],
                "max_tokens": 16,
                "temperature": 0,
            }
            r = httpx.post(
                url,
                json=payload,
                headers={"Authorization": f"Bearer {cfg.api_key}", "Content-Type": "application/json"},
                timeout=20,
                follow_redirects=True,
            )
            raw = r.text or ""
            # HTML 响应、401/404 都说明这个端点不是 OpenAI 兼容格式，降级到 Anthropic
            if raw.lstrip().startswith("<"):
                return None
            if r.status_code in (401, 403, 404):
                return None
            if not r.is_success:
                return TestResult(ok=False, message=f"HTTP {r.status_code}: {raw[:300]}")
            try:
                data = r.json()
            except Exception:
                return None
            choices = data.get("choices") or []
            if not choices:
                return None
            content = (choices[0].get("message") or {}).get("content") or ""
            return TestResult(ok=True, message="连接成功（OpenAI 兼容）", model_response=content.strip())

        def try_anthropic() -> TestResult:
            url = base + "/v1/messages"
            payload = {
                "model": cfg.model,
                "max_tokens": 16,
                "messages": [{"role": "user", "content": "回复 OK"}],
            }
            r = httpx.post(
                url,
                json=payload,
                headers={
                    "x-api-key": cfg.api_key,
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json",
                },
                timeout=20,
                follow_redirects=True,
            )
            raw = r.text or ""
            if not r.is_success:
                return TestResult(ok=False, message=f"HTTP {r.status_code}: {raw[:300]}")
            if not raw.strip() or raw.lstrip().startswith("<"):
                return TestResult(ok=False, message=f"响应非 JSON：{raw[:300]}")
            try:
                data = r.json()
            except Exception:
                return TestResult(ok=False, message=f"响应非 JSON：{raw[:200]}")
            content_blocks = data.get("content") or []
            content = content_blocks[0].get("text", "") if content_blocks else ""
            return TestResult(ok=True, message="连接成功（Anthropic 原生）", model_response=content.strip())

        result = try_openai()
        if result is not None:
            return result
        return try_anthropic()

    except httpx.ConnectError as e:
        return TestResult(ok=False, message=f"无法连接到 {cfg.api_base}：{e}")
    except httpx.TimeoutException:
        return TestResult(ok=False, message="连接超时（20s），请检查网络或 API Base URL")
    except Exception as e:
        return TestResult(ok=False, message=str(e))


# ── token 用量统计 ────────────────────────────────────────────────────────────

@router.get("/stats/tokens", response_model=ModelStatsOut)
def token_stats(db: Session = Depends(get_db)):
    rows = (
        db.query(
            PerfEvent.model,
            func.count(PerfEvent.id).label("total_calls"),
            func.coalesce(func.sum(PerfEvent.prompt_tokens), 0).label("prompt_tokens"),
            func.coalesce(func.sum(PerfEvent.completion_tokens), 0).label("completion_tokens"),
            func.coalesce(func.sum(PerfEvent.total_tokens), 0).label("total_tokens"),
            func.coalesce(func.sum(PerfEvent.cost_usd), 0).label("cost_usd"),
        )
        .filter(PerfEvent.model.isnot(None))
        .group_by(PerfEvent.model)
        .all()
    )
    by_model = [
        TokenStats(
            model=r.model,
            total_calls=r.total_calls,
            prompt_tokens=int(r.prompt_tokens),
            completion_tokens=int(r.completion_tokens),
            total_tokens=int(r.total_tokens),
            cost_usd=float(r.cost_usd or 0),
        )
        for r in rows
    ]
    total_cost = sum(m.cost_usd for m in by_model)
    total_tokens = sum(m.total_tokens for m in by_model)
    return ModelStatsOut(by_model=by_model, total_cost_usd=total_cost, total_tokens=total_tokens)
