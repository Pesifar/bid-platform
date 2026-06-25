"""LLM 调用封装：读标、元数据提取、多模型编排"""

from __future__ import annotations

import json
from typing import Any

import httpx
from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from app.config import get_settings

settings = get_settings()


PARSE_TENDER_PROMPT = """你是招标文件分析专家。请从招标文件中提取：
1. 评分表（每项要求、分值、是否必答）
2. 资格项（可能不在评分表内）
3. 投标格式模板章节结构
4. 保证金/履约金等商务信息
5. 总分与合格线

输出严格 JSON：
{
  "requirements": [
    {
      "id": "req-1",
      "section": "商务|技术|资格",
      "title": "要求标题",
      "description": "详细描述",
      "score": 5.0,
      "is_mandatory": true,
      "template_slot": "第一章/1.1"
    }
  ],
  "template_structure": ["章节1", "章节2"],
  "deposit_info": {"保证金": "50万"},
  "max_score": 100,
  "pass_threshold": 60
}
"""


METADATA_PROMPT = """为以下文档片段生成内容性元数据标签（JSON）：
{
  "topics": ["驻场管理", "人员招聘"],
  "doc_type": "人力方案",
  "industry": "general|energy|finance",
  "keywords": ["招聘", "进场", "培训"],
  "summary": "一句话摘要"
}
"""


def _load_active_config() -> tuple[str, str, str, str]:
    """从 DB 读取激活的模型配置；无记录时回退到 settings。"""
    try:
        from app.db import SessionLocal
        from app.models.entities import ModelConfig

        db = SessionLocal()
        try:
            cfg = db.query(ModelConfig).filter(ModelConfig.is_active == True).first()  # noqa: E712
            if cfg:
                return (
                    cfg.api_base,
                    cfg.api_key,
                    cfg.model,
                    cfg.embedding_model or settings.embedding_model,
                )
        finally:
            db.close()
    except Exception:
        pass
    return (
        settings.llm_api_base,
        settings.llm_api_key,
        settings.llm_model,
        settings.embedding_model,
    )


def _is_anthropic_model(model: str) -> bool:
    return model.startswith("claude-")


class LLMService:
    def __init__(self):
        api_base, api_key, model, embedding_model = _load_active_config()
        self._api_base = api_base.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._embedding_model = embedding_model
        self._available = bool(api_key)
        self._use_anthropic = _is_anthropic_model(model)
        # OpenAI client 作为兜底（非 claude 模型使用）
        self._openai = OpenAI(
            api_key=api_key or "sk-placeholder",
            base_url=api_base,
        )

    def is_available(self) -> bool:
        return self._available

    def _chat_anthropic(self, system: str, user: str, json_mode: bool = False) -> str:
        """走 Anthropic 原生 /v1/messages 协议。"""
        messages: list[dict] = [{"role": "user", "content": user}]
        if json_mode:
            messages[0]["content"] = user + "\n\n请以 JSON 格式输出，不要包含任何其他内容。"
        payload: dict[str, Any] = {
            "model": self._model,
            "max_tokens": 8192,
            "system": system,
            "messages": messages,
        }
        url = self._api_base + "/v1/messages"
        resp = httpx.post(
            url,
            json=payload,
            headers={
                "x-api-key": self._api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            timeout=120,
        )
        resp.raise_for_status()
        data = resp.json()
        return (data.get("content") or [{}])[0].get("text") or ""

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8))
    def chat(self, system: str, user: str, json_mode: bool = False) -> str:
        if self._use_anthropic:
            return self._chat_anthropic(system, user, json_mode)
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.1,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        resp = self._openai.chat.completions.create(**kwargs)
        return resp.choices[0].message.content or ""

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if not self._available or self._use_anthropic:
            # Anthropic 无原生 embedding API，降级本地
            from app.knowledge.local_embedder import get_local_embedder
            embedder = get_local_embedder(settings.embedding_dim)
            return embedder.embed(texts)
        resp = self._openai.embeddings.create(
            model=self._embedding_model,
            input=texts,
        )
        return [item.embedding for item in resp.data]

    def parse_tender(self, document_text: str) -> dict:
        """读标：招标文件 → 评分表 + 需求清单"""
        if not self._available:
            raise RuntimeError("未配置 LLM_API_KEY，读标功能需要 LLM（P0 阶段仅知识库可用）")
        raw = self.chat(
            PARSE_TENDER_PROMPT,
            f"招标文件内容：\n\n{document_text[:120000]}",
            json_mode=True,
        )
        return json.loads(raw)

    def extract_metadata(self, chunk_text: str) -> dict:
        if not self._available:
            raise RuntimeError("LLM 不可用")
        raw = self.chat(METADATA_PROMPT, chunk_text[:4000], json_mode=True)
        return json.loads(raw)
