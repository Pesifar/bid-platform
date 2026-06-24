"""评分预评估：对照知识库判断每项是否满足、预估得分"""

from __future__ import annotations

from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.models.entities import BidTask
from app.schemas.bid import (
    RequirementItem,
    ScoringItem,
    ScoringResult,
    ScoringSummary,
    SectionScore,
)
from app.services.matching_service import MatchingService


class ScoringService:
    CONFIDENCE_THRESHOLD = 0.25

    def __init__(self, db: Session):
        self.db = db
        self.matcher = MatchingService(db)

    def score(
        self,
        task: BidTask,
        domain: str = "general",
        partial_credit: bool = True,
        use_history_match: bool = False,
    ) -> ScoringResult:
        if not task.parse_result:
            raise ValueError("请先完成招标文件解析")

        items: List[ScoringItem] = []
        total = 0.0
        max_score = float(task.parse_result.get("max_score", 100))
        requirements = task.parse_result.get("requirements", [])

        if not requirements:
            raise ValueError("解析结果中无评分项，请检查招标文件格式")

        for raw in requirements:
            req = RequirementItem(**raw)
            matches = self.matcher.match_requirement(
                title=req.title,
                description=req.description,
                section=req.section,
                domain=domain,
            )
            best_conf = max((m.confidence for m in matches), default=0.0)
            satisfied = best_conf >= self.CONFIDENCE_THRESHOLD and len(matches) > 0

            item_score = float(req.score or 0)
            if satisfied:
                if partial_credit and best_conf < 1.0 and item_score > 0:
                    est = round(item_score * best_conf, 2)
                else:
                    est = item_score
            else:
                est = 0.0

            total += est
            gap_reason = None
            if not satisfied:
                if req.is_mandatory:
                    gap_reason = "资格/必答项未匹配到素材，存在废标风险"
                else:
                    gap_reason = "知识库中未找到足够匹配的素材"

            items.append(
                ScoringItem(
                    requirement=req,
                    satisfied=satisfied,
                    estimated_score=est,
                    matched_assets=matches[:3],
                    gap_reason=gap_reason,
                    match_confidence=round(best_conf, 3),
                )
            )

        if use_history_match:
            from app.services.historical_bid_writer import HistoricalBidWriter

            items = HistoricalBidWriter(self.db).enrich_scoring_with_history(
                items, domain=domain
            )
            total = sum(i.estimated_score for i in items)

        threshold = task.parse_result.get("pass_threshold")
        mandatory_gaps = [
            i for i in items if i.requirement.is_mandatory and not i.satisfied
        ]
        recommend = (
            total >= float(threshold)
            if threshold is not None
            else total >= max_score * 0.6
        ) and len(mandatory_gaps) == 0

        recommend_reason = self._recommend_reason(
            total, max_score, threshold, mandatory_gaps, recommend
        )
        section_scores = self._section_scores(items)

        result = ScoringResult(
            task_id=task.id,
            total_score=round(total, 2),
            max_score=max_score,
            pass_threshold=threshold,
            recommend_bid=recommend,
            recommend_reason=recommend_reason,
            items=items,
            deposit_info=task.parse_result.get("deposit_info"),
            section_scores=section_scores,
            mandatory_gap_count=len(mandatory_gaps),
            parse_mode=task.parse_result.get("parse_mode", "unknown"),
        )

        task.scoring_result = result.model_dump()
        task.total_score = result.total_score
        task.domain = domain
        task.status = "scored"
        self.db.commit()
        return result

    def get_result(self, task_id: str) -> ScoringResult:
        task = self.db.query(BidTask).filter(BidTask.id == task_id).first()
        if not task or not task.scoring_result:
            raise ValueError("评分结果不存在")
        return ScoringResult(**task.scoring_result)

    def get_summary(self, task_id: str) -> ScoringSummary:
        result = self.get_result(task_id)
        return ScoringSummary(
            task_id=result.task_id,
            total_score=result.total_score,
            max_score=result.max_score,
            pass_threshold=result.pass_threshold,
            score_rate=round(result.total_score / result.max_score, 3)
            if result.max_score
            else 0,
            recommend_bid=result.recommend_bid,
            recommend_reason=result.recommend_reason,
            section_scores=result.section_scores,
            mandatory_gap_count=result.mandatory_gap_count,
            satisfied_count=sum(1 for i in result.items if i.satisfied),
            total_requirements=len(result.items),
        )

    def _section_scores(self, items: List[ScoringItem]) -> List[SectionScore]:
        buckets: Dict[str, Dict[str, float]] = {}
        for item in items:
            sec = item.requirement.section
            if sec not in buckets:
                buckets[sec] = {"estimated": 0.0, "max": 0.0}
            buckets[sec]["estimated"] += item.estimated_score
            buckets[sec]["max"] += float(item.requirement.score or 0)

        return [
            SectionScore(
                section=sec,
                estimated_score=round(v["estimated"], 2),
                max_score=round(v["max"], 2),
                satisfaction_rate=round(v["estimated"] / v["max"], 3) if v["max"] else 0,
            )
            for sec, v in sorted(buckets.items())
        ]

    def _recommend_reason(
        self,
        total: float,
        max_score: float,
        threshold: Optional[float],
        mandatory_gaps: List[ScoringItem],
        recommend: bool,
    ) -> str:
        if mandatory_gaps:
            titles = "、".join(i.requirement.title[:20] for i in mandatory_gaps[:3])
            return f"存在 {len(mandatory_gaps)} 项资格/必答缺口（如：{titles}），不建议投标"
        if threshold is not None and total < threshold:
            return f"预估得分 {total:.1f} 低于合格线 {threshold:.1f}，不建议投标"
        if recommend:
            rate = total / max_score * 100 if max_score else 0
            return f"预估得分 {total:.1f}/{max_score:.1f}（{rate:.0f}%），建议进入标书编制"
        return f"预估得分 {total:.1f}/{max_score:.1f}，竞争力不足，请人工复核"
