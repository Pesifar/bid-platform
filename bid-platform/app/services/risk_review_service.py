"""风险审查：交付前废标项/缺项/格式复核（对标喜鹊 /riskReview）"""

from __future__ import annotations

from typing import List, Optional

from app.schemas.bid import ScoringItem


RISK_RULES = [
    {
        "id": "mandatory_gap",
        "name": "资格/必答项未响应",
        "level": "high",
        "check": lambda items: [
            i for i in items if i.requirement.is_mandatory and not i.satisfied
        ],
    },
    {
        "id": "low_confidence",
        "name": "匹配置信度过低",
        "level": "medium",
        "check": lambda items: [
            i
            for i in items
            if not i.satisfied and i.match_confidence > 0 and i.match_confidence < 0.3
        ],
    },
    {
        "id": "no_match",
        "name": "评分项完全无素材",
        "level": "high",
        "check": lambda items: [
            i for i in items if not i.matched_assets and (i.requirement.score or 0) > 0
        ],
    },
    {
        "id": "score_below_threshold",
        "name": "预估总分低于合格线",
        "level": "medium",
        "check": lambda items: [],
    },
]


class RiskReviewService:
    def review(
        self,
        scoring_items: List[ScoringItem],
        total_score: float,
        max_score: float,
        pass_threshold: Optional[float] = None,
        outline: Optional[dict] = None,
    ) -> dict:
        findings: List[dict] = []

        for rule in RISK_RULES:
            if rule["id"] == "score_below_threshold":
                threshold = pass_threshold or max_score * 0.6
                if total_score < threshold:
                    findings.append(
                        {
                            "rule_id": rule["id"],
                            "name": rule["name"],
                            "level": rule["level"],
                            "message": f"预估得分 {total_score:.1f} 低于合格线 {threshold:.1f}",
                            "items": [],
                        }
                    )
                continue

            hits = rule["check"](scoring_items)
            if hits:
                findings.append(
                    {
                        "rule_id": rule["id"],
                        "name": rule["name"],
                        "level": rule["level"],
                        "message": f"发现 {len(hits)} 项风险",
                        "items": [
                            {
                                "title": h.requirement.title,
                                "section": h.requirement.section,
                                "gap_reason": h.gap_reason,
                            }
                            for h in hits[:10]
                        ],
                    }
                )

        if outline:
            gap_sections = outline.get("gap_sections", 0)
            if gap_sections > 0:
                findings.append(
                    {
                        "rule_id": "outline_gap",
                        "name": "大纲存在待补充章节",
                        "level": "medium",
                        "message": f"{gap_sections} 个章节尚无匹配素材",
                        "items": [],
                    }
                )

        high_count = sum(1 for f in findings if f["level"] == "high")
        passed = high_count == 0

        return {
            "passed": passed,
            "risk_level": "low" if passed else ("high" if high_count else "medium"),
            "finding_count": len(findings),
            "high_risk_count": high_count,
            "findings": findings,
            "recommendation": (
                "可进入定稿流程"
                if passed
                else "存在废标风险，建议补充素材或人工复核后再提交"
            ),
        }
