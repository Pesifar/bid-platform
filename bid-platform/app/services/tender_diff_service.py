"""招标文件演变对比：当前招标与历史标书包招标要求差异"""

from __future__ import annotations

from pathlib import Path
from typing import List, Set

from sqlalchemy.orm import Session

from app.services.historical_bid_writer import HistoricalBidWriter
from app.services.tender_reader import TenderReader


class TenderDiffService:
    def __init__(self, db: Session):
        self.db = db
        self.historical = HistoricalBidWriter(db)
        self.reader = TenderReader()

    def compare(
        self,
        task_id: str,
        current_requirements: list,
        domain: str = "general",
    ) -> dict:
        current_titles = {
            self._norm(r.get("title", "")) for r in current_requirements if r.get("title")
        }
        current_ids = {r.get("id") for r in current_requirements if r.get("id")}

        comparisons = []
        packages = self.historical.find_similar_packages(domain=domain, limit=5)

        for pkg in packages:
            tender_path = pkg.get("tender_file")
            if not tender_path or not Path(tender_path).exists():
                continue

            try:
                parsed = self.reader.read(
                    Path(tender_path).read_bytes(), Path(tender_path).name
                )
            except Exception:
                continue

            hist_reqs = parsed.get("requirements", [])
            hist_titles = {
                self._norm(r.get("title", "")) for r in hist_reqs if r.get("title")
            }

            added = sorted(current_titles - hist_titles)
            removed = sorted(hist_titles - current_titles)
            common = sorted(current_titles & hist_titles)

            comparisons.append(
                {
                    "package_id": pkg["id"],
                    "package_name": pkg["name"],
                    "domain": pkg.get("domain"),
                    "tender_file": tender_path,
                    "current_count": len(current_titles),
                    "historical_count": len(hist_titles),
                    "common_count": len(common),
                    "added_requirements": added[:20],
                    "removed_requirements": removed[:20],
                    "change_rate": round(
                        (len(added) + len(removed))
                        / max(len(current_titles | hist_titles), 1),
                        3,
                    ),
                }
            )

        comparisons.sort(key=lambda c: c["change_rate"])

        return {
            "task_id": task_id,
            "current_requirement_count": len(current_ids),
            "comparisons": comparisons,
            "summary": (
                "未找到可对比的历史招标文件"
                if not comparisons
                else f"已与 {len(comparisons)} 套历史标书包对比招标要求变化"
            ),
        }

    def _norm(self, title: str) -> str:
        return title.strip().replace(" ", "")[:80]
