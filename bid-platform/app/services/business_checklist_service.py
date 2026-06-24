"""商务资料清单：从招标文件提取资质/人员/财务准备项（对标喜鹊商务资料清单模式）"""

from __future__ import annotations

from typing import Dict, List


BUSINESS_KEYWORDS = {
    "资质": ["资质", "认证", "ISO", "CMMI", "证书", "营业执照"],
    "财务": ["财务", "报表", "审计", "纳税", "收入", "资产"],
    "人员": ["人员", "项目经理", "工程师", "驻场", "社保", "证书"],
    "案例": ["案例", "业绩", "合同", "验收", "同类项目"],
    "其他": ["保证金", "授权", "承诺", "函"],
}


class BusinessChecklistService:
    def build(self, requirements: List[dict], scoring_items: List[dict] = None) -> dict:
        scoring_map = {s["requirement"]["id"]: s for s in (scoring_items or [])}
        checklist: Dict[str, List[dict]] = {k: [] for k in BUSINESS_KEYWORDS}

        for raw in requirements:
            section = raw.get("section", "")
            title = raw.get("title", "")
            desc = raw.get("description", "")
            combined = f"{section} {title} {desc}"
            category = self._categorize(combined)
            score_info = scoring_map.get(raw.get("id"))
            satisfied = score_info.get("satisfied") if score_info else None
            assets = score_info.get("matched_assets", []) if score_info else []

            checklist[category].append(
                {
                    "id": raw.get("id"),
                    "title": title,
                    "description": desc,
                    "is_mandatory": raw.get("is_mandatory", False),
                    "satisfied": satisfied,
                    "materials": [
                        {"title": a.get("title"), "path": a.get("file_path")}
                        for a in assets[:3]
                    ],
                    "status": "ready" if satisfied else ("missing" if satisfied is False else "unknown"),
                }
            )

        total = sum(len(v) for v in checklist.values())
        ready = sum(1 for items in checklist.values() for i in items if i["status"] == "ready")

        return {
            "categories": checklist,
            "summary": {
                "total_items": total,
                "ready_items": ready,
                "missing_items": sum(
                    1 for items in checklist.values() for i in items if i["status"] == "missing"
                ),
                "completion_rate": round(ready / total, 3) if total else 0,
            },
        }

    def _categorize(self, text: str) -> str:
        for cat, keywords in BUSINESS_KEYWORDS.items():
            if cat == "其他":
                continue
            if any(kw in text for kw in keywords):
                return cat
        return "其他"
