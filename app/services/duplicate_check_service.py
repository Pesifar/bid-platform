"""标书查重：将当前匹配素材与历史中标标书比对相似度"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import List

from sqlalchemy.orm import Session

from app.schemas.bid import ScoringItem
from app.services.historical_bid_writer import HistoricalBidWriter


class DuplicateCheckService:
    HIGH_THRESHOLD = 0.72
    MEDIUM_THRESHOLD = 0.55

    def __init__(self, db: Session):
        self.db = db
        self.historical = HistoricalBidWriter(db)

    def check(self, task_id: str, items: List[ScoringItem], domain: str = "general") -> dict:
        packages = self.historical.find_similar_packages(domain=domain, limit=10)
        historical_texts = self._load_historical_texts(packages)

        findings = []
        for item in items:
            if not item.matched_assets:
                continue
            primary = item.matched_assets[0]
            source = (primary.chunk_text or primary.title or "").strip()
            if len(source) < 40:
                continue

            for pkg in packages:
                bid_path = pkg.get("bid_file")
                if not bid_path:
                    continue
                hist_text = historical_texts.get(bid_path, "")
                if not hist_text:
                    continue

                ratio = self._best_similarity(source, hist_text)
                if ratio < self.MEDIUM_THRESHOLD:
                    continue

                findings.append(
                    {
                        "requirement_id": item.requirement.id,
                        "requirement_title": item.requirement.title,
                        "section": item.requirement.section,
                        "matched_asset": primary.title,
                        "historical_package": pkg["name"],
                        "historical_file": bid_path,
                        "similarity": round(ratio, 3),
                        "risk_level": "high" if ratio >= self.HIGH_THRESHOLD else "medium",
                        "snippet": source[:160],
                    }
                )

        findings.sort(key=lambda f: f["similarity"], reverse=True)
        high = sum(1 for f in findings if f["risk_level"] == "high")

        return {
            "task_id": task_id,
            "checked_items": len(items),
            "historical_packages": len(packages),
            "finding_count": len(findings),
            "high_risk_count": high,
            "passed": high == 0,
            "findings": findings[:30],
            "recommendation": (
                "未发现与历史中标标书的高重复段落"
                if not findings
                else f"发现 {len(findings)} 处相似段落，其中 {high} 处高风险，建议人工调整表述或替换素材"
            ),
        }

    def _load_historical_texts(self, packages: list) -> dict[str, str]:
        texts: dict[str, str] = {}
        for pkg in packages:
            path = pkg.get("bid_file")
            if not path or path in texts:
                continue
            p = Path(path)
            if not p.exists():
                continue
            try:
                from app.knowledge.parser import DocumentParser

                parsed = DocumentParser().parse_file(str(p))
                texts[path] = parsed.full_text[:50000]
            except Exception:
                texts[path] = ""
        return texts

    def _best_similarity(self, source: str, target: str) -> float:
        src = self._normalize(source)
        if len(src) < 30:
            return 0.0

        # 滑动窗口取最高相似度
        window = min(len(src) + 40, 600)
        best = 0.0
        step = max(80, window // 4)
        tgt = self._normalize(target)
        for i in range(0, max(1, len(tgt) - window), step):
            chunk = tgt[i : i + window]
            ratio = SequenceMatcher(None, src, chunk).ratio()
            if ratio > best:
                best = ratio
            if best >= 0.9:
                break
        return best

    def _normalize(self, text: str) -> str:
        text = re.sub(r"\s+", "", text)
        return text[:2000]
