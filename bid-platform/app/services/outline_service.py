"""大纲生成：读标后先搭目录结构（对标喜鹊 /outline2）"""

from __future__ import annotations

from typing import Dict, List, Optional

from app.schemas.bid import BidModule, RequirementItem, ScoringItem


MODULE_SECTION_MAP = {
    "商务": BidModule.BUSINESS,
    "资格": BidModule.BUSINESS,
    "资质": BidModule.BUSINESS,
    "案例": BidModule.BUSINESS,
    "技术": BidModule.TECHNICAL,
    "方案": BidModule.TECHNICAL,
    "人员": BidModule.TECHNICAL,
}


class OutlineService:
    """从解析结果 + 评分匹配生成可编辑投标大纲"""

    def generate(
        self,
        requirements: List[dict],
        scoring_items: Optional[List[ScoringItem]] = None,
        template_structure: Optional[List[str]] = None,
    ) -> dict:
        scoring_map: Dict[str, ScoringItem] = {}
        if scoring_items:
            scoring_map = {i.requirement.id: i for i in scoring_items}

        chapters: List[dict] = []
        business_sections: List[dict] = []
        technical_sections: List[dict] = []

        for i, raw in enumerate(requirements, 1):
            req = RequirementItem(**raw)
            score_item = scoring_map.get(req.id)
            section = {
                "index": f"1.{i}",
                "id": req.id,
                "title": req.title,
                "section": req.section,
                "score": req.score,
                "is_mandatory": req.is_mandatory,
                "module": self._module_for(req.section).value,
                "satisfied": score_item.satisfied if score_item else None,
                "matched_assets": [
                    {"title": a.title, "file_path": a.file_path}
                    for a in (score_item.matched_assets if score_item else [])
                ],
                "status": self._status(req, score_item),
                "children": [],
            }
            if section["module"] == BidModule.BUSINESS.value:
                business_sections.append(section)
            else:
                technical_sections.append(section)

        if business_sections:
            chapters.append(
                {
                    "chapter": 1,
                    "title": "商务投标文件",
                    "module": BidModule.BUSINESS.value,
                    "sections": business_sections,
                }
            )
        if technical_sections:
            chapters.append(
                {
                    "chapter": 2 if business_sections else 1,
                    "title": "技术投标文件",
                    "module": BidModule.TECHNICAL.value,
                    "sections": technical_sections,
                }
            )

        return {
            "chapters": chapters,
            "template_structure": template_structure or [],
            "total_sections": len(requirements),
            "ready_sections": sum(
                1 for c in chapters for s in c["sections"] if s["status"] == "ready"
            ),
            "gap_sections": sum(
                1 for c in chapters for s in c["sections"] if s["status"] == "gap"
            ),
        }

    def _module_for(self, section: str) -> BidModule:
        for key, mod in MODULE_SECTION_MAP.items():
            if key in section:
                return mod
        return BidModule.TECHNICAL

    def _status(self, req: RequirementItem, score_item: Optional[ScoringItem]) -> str:
        if score_item and score_item.satisfied:
            return "ready"
        if req.is_mandatory:
            return "risk"
        return "gap"
