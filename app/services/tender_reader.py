"""读标服务：LLM 优先，规则解析兜底（P1）"""

from __future__ import annotations

import logging

from app.knowledge.parser import DocumentParser
from app.services.llm_service import LLMService
from app.services.tender_parser import RuleBasedTenderParser

logger = logging.getLogger(__name__)


class TenderReader:
    def __init__(self):
        self.parser = DocumentParser()
        self.llm = LLMService()
        self.rule_parser = RuleBasedTenderParser()

    def read(self, file_bytes: bytes, filename: str) -> dict:
        # 解析一次，LLM 与规则两条路径都复用同一个 ParsedDocument；
        # full_text 一并返回，供下游（领域识别等）复用，避免重复解析。
        parsed = self.parser.parse_bytes(file_bytes, filename)

        if self.llm.is_available():
            try:
                result = self.llm.parse_tender(parsed.full_text)
                result["source_filename"] = filename
                result["template_structure"] = result.get("template_structure", [])
                result["parse_mode"] = "llm"
                if not result.get("requirements"):
                    raise ValueError("LLM 未提取到评分项，回退规则解析")
                if not result.get("summary"):
                    result["summary"] = self._build_summary(result)
                result["full_text"] = parsed.full_text
                return result
            except Exception as exc:
                logger.warning("LLM 读标失败，回退规则解析: %s", exc)

        result = self.rule_parser.parse_document(parsed, filename)
        result["full_text"] = parsed.full_text
        return result

    def read_file(self, path: str) -> dict:
        with open(path, "rb") as f:
            return self.read(f.read(), path.split("/")[-1])

    def _build_summary(self, result: dict) -> dict:
        reqs = result.get("requirements", [])
        by_section: dict = {}
        for r in reqs:
            sec = r.get("section", "其他")
            by_section[sec] = by_section.get(sec, 0) + float(r.get("score") or 0)
        max_score = float(result.get("max_score") or sum(by_section.values()) or 100)
        return {
            "requirement_count": len(reqs),
            "max_score": max_score,
            "pass_threshold": result.get("pass_threshold", max_score * 0.6),
            "sections": by_section,
        }
