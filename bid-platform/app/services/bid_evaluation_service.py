"""投标评估：基于评分结果输出投/慎投/不投建议与缺口清单"""

from __future__ import annotations

from typing import Any, Dict, List

from app.schemas.bid import ScoringResult, TenderParseResult


class BidEvaluationService:
    CASE_KEYWORDS = ("案例", "业绩", "合同", "同类项目", "项目经验")
    QUAL_KEYWORDS = ("资质", "资格", "营业执照", "财务", "纳税", "社保", "证书")

    def build(
        self,
        task_id: str,
        scoring: ScoringResult,
        parse: TenderParseResult | None = None,
    ) -> dict:
        score_rate = (
            scoring.total_score / scoring.max_score if scoring.max_score else 0.0
        )
        tier, tier_label = self._tier(
            score_rate, scoring.mandatory_gap_count, scoring.recommend_bid
        )

        key_gaps = [
            {
                "id": item.requirement.id,
                "title": item.requirement.title,
                "section": item.requirement.section,
                "score": item.requirement.score,
                "estimated_score": item.estimated_score,
                "is_mandatory": item.requirement.is_mandatory,
                "gap_reason": item.gap_reason or "素材未匹配",
            }
            for item in scoring.items
            if not item.satisfied or item.estimated_score == 0
        ]
        key_gaps.sort(
            key=lambda g: (not g["is_mandatory"], -(g["score"] or 0)),
        )

        qualification_gaps = self._filter_gaps(key_gaps, self.QUAL_KEYWORDS)
        case_gaps = self._filter_gaps(key_gaps, self.CASE_KEYWORDS)

        template_slots = []
        if parse and parse.template_structure:
            covered = {item.requirement.template_slot for item in scoring.items if item.satisfied}
            template_slots = [
                {
                    "slot": slot,
                    "covered": slot in covered or any(slot in item.requirement.title for item in scoring.items if item.satisfied),
                }
                for slot in parse.template_structure
            ]

        return {
            "task_id": task_id,
            "total_score": scoring.total_score,
            "max_score": scoring.max_score,
            "score_rate": round(score_rate, 4),
            "pass_threshold": scoring.pass_threshold,
            "mandatory_gap_count": scoring.mandatory_gap_count,
            "recommend_bid": scoring.recommend_bid,
            "recommend_reason": scoring.recommend_reason,
            "tier": tier,
            "tier_label": tier_label,
            "section_scores": [s.model_dump() for s in scoring.section_scores],
            "key_gaps": key_gaps[:15],
            "qualification_gaps": qualification_gaps,
            "case_gaps": case_gaps,
            "deposit_info": scoring.deposit_info or (parse.deposit_info if parse else None),
            "template_coverage": template_slots,
            "satisfied_count": sum(1 for i in scoring.items if i.satisfied),
            "total_requirements": len(scoring.items),
        }

    def _tier(
        self, score_rate: float, mandatory_gaps: int, recommend_bid: bool
    ) -> tuple[str, str]:
        if recommend_bid and mandatory_gaps == 0 and score_rate >= 0.65:
            return "bid", "建议投标"
        if score_rate >= 0.45 and mandatory_gaps <= 2:
            return "caution", "谨慎投标"
        return "reject", "不建议投标"

    def _filter_gaps(self, gaps: List[Dict[str, Any]], keywords: tuple[str, ...]) -> List[Dict[str, Any]]:
        return [
            g
            for g in gaps
            if any(k in f"{g['title']} {g['section']}" for k in keywords)
        ]
