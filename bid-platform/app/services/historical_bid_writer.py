"""以标写标：参照历史中标标书匹配改写（对标喜鹊专项模式，内容仍来自知识库）"""

from __future__ import annotations

from typing import List, Optional

from sqlalchemy.orm import Session

from app.models.entities import HistoricalBidPackage
from app.schemas.bid import MatchedAsset, ScoringItem
from app.services.matching_service import MatchingService


class HistoricalBidWriter:
    """
    以标写标：找到最相似的历史中标包，从其投标文件中抽取对应章节。
    原则：不 AI 编造，只复用历史中标材料。
    """

    def __init__(self, db: Session):
        self.db = db
        self.matcher = MatchingService(db)

    def find_similar_packages(self, domain: str = "general", limit: int = 3) -> List[dict]:
        q = self.db.query(HistoricalBidPackage)
        if domain != "general":
            q = q.filter(HistoricalBidPackage.domain.in_([domain, "general"]))
        packages = q.order_by(HistoricalBidPackage.created_at.desc()).limit(limit).all()
        return [
            {
                "id": p.id,
                "name": p.name,
                "domain": p.domain,
                "tender_file": p.tender_file,
                "bid_file": p.bid_file,
                "scoring_file": p.scoring_file,
            }
            for p in packages
        ]

    def _historical_bid_paths(self, domain: str = "general") -> set[str]:
        paths: set[str] = set()
        for pkg in self.find_similar_packages(domain=domain, limit=20):
            if pkg.get("bid_file"):
                paths.add(pkg["bid_file"])
        return paths

    def write_from_history(
        self,
        item: ScoringItem,
        domain: str = "general",
    ) -> Optional[MatchedAsset]:
        """为单个评分项从历史中标文件中找最相似内容"""
        hist_paths = self._historical_bid_paths(domain)
        if not hist_paths:
            return None

        matches = self.matcher.match_requirement(
            title=item.requirement.title,
            description=item.requirement.description,
            section=item.requirement.section,
            domain=domain,
        )
        hist_matches = [m for m in matches if m.file_path in hist_paths]
        if not hist_matches:
            return None

        best = max(hist_matches, key=lambda m: m.confidence)
        return best.model_copy(update={"match_type": "historical_bid"})

    def enrich_scoring_with_history(
        self,
        items: List[ScoringItem],
        domain: str = "general",
    ) -> List[ScoringItem]:
        """对未满足项尝试从历史中标补充匹配"""
        enriched = []
        for item in items:
            if item.satisfied and item.matched_assets:
                enriched.append(item)
                continue
            hist = self.write_from_history(item, domain=domain)
            if hist:
                assets = list(item.matched_assets) + [hist]
                conf = max(item.match_confidence, hist.confidence)
                item_score = float(item.requirement.score or 0)
                est = round(item_score * conf, 2) if item_score else 0.0
                item = item.model_copy(
                    update={
                        "matched_assets": assets[:3],
                        "satisfied": True,
                        "estimated_score": est,
                        "match_confidence": conf,
                        "gap_reason": None,
                    }
                )
            enriched.append(item)
        return enriched
