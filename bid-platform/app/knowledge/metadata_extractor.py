"""元数据提取：规则引擎 + 可选 LLM 增强"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.services.llm_service import LLMService


MATERIAL_KEYWORDS = {
    "营业执照": ["营业执照", "统一社会信用代码"],
    "财务报表": ["财务报表", "资产负债表", "利润表", "审计报告"],
    "纳税证明": ["纳税", "缴税", "税务"],
    "社保证明": ["社保", "社会保险", "参保"],
    "资质证书": ["资质", "认证", "ISO", "CMMI", "高新技术企业"],
    "法人身份证": ["法人", "身份证", "法定代表人"],
}

SOLUTION_KEYWORDS = {
    "人力方案": ["招聘", "人员", "驻场", "团队", "进场"],
    "信息安全": ["信息安全", "等保", "网络安全", "数据安全"],
    "驻场管理": ["驻场", "考勤", "现场管理", "服务管理"],
    "培训方案": ["培训", "上岗", "技能提升"],
    "运维方案": ["运维", "7x24", "故障", "SLA"],
    "ITO方案": ["ITO", "外包", "服务目录"],
}

CASE_KEYWORDS = {
    "合同案例": ["合同", "案例", "业绩", "验收", "结算"],
}


class MetadataExtractor:
    def __init__(self, llm: LLMService | None = None, use_llm: bool = False):
        self.llm = llm
        self.use_llm = use_llm and llm is not None and llm.is_available()

    def extract(
        self,
        *,
        text: str,
        filename: str,
        category: str,
        domain: str,
    ) -> dict:
        meta = self._rule_extract(text, filename, category, domain)
        if self.use_llm:
            try:
                llm_meta = self.llm.extract_metadata(text)  # type: ignore[union-attr]
                meta.update({k: v for k, v in llm_meta.items() if v})
            except Exception:
                pass
        return meta

    def _rule_extract(self, text: str, filename: str, category: str, domain: str) -> dict:
        combined = f"{filename}\n{text[:2000]}"
        keyword_map = {
            "material": MATERIAL_KEYWORDS,
            "solution": SOLUTION_KEYWORDS,
            "case": CASE_KEYWORDS,
        }.get(category, SOLUTION_KEYWORDS)

        topics: list[str] = []
        keywords: list[str] = []
        doc_type = "未分类"

        for dtype, kws in keyword_map.items():
            hits = [kw for kw in kws if kw in combined]
            if hits:
                if doc_type == "未分类":
                    doc_type = dtype
                topics.append(dtype)
                keywords.extend(hits)

        topics = list(dict.fromkeys(topics))
        keywords = list(dict.fromkeys(keywords))[:12]

        return {
            "topics": topics or [category],
            "doc_type": doc_type,
            "industry": domain,
            "keywords": keywords,
            "summary": self._summarize(text),
            "source_filename": filename,
        }

    def _summarize(self, text: str) -> str:
        line = text.strip().split("\n")[0] if text.strip() else ""
        return line[:120] if line else "无摘要"
