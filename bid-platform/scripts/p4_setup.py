#!/usr/bin/env python3
"""P4 验证：对标喜鹊标书 — 大纲 / 风险审查 / 商务清单 / 以标写标 / 单章节"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.db import SessionLocal, init_db
from app.services.bid_orchestrator import BidOrchestrator

DEFAULT_TENDER = ROOT / "data/historical_bids/bid-001-政务云/招标文件.docx"


def main():
    init_db()
    db = SessionLocal()
    orch = BidOrchestrator(db)

    if not DEFAULT_TENDER.exists():
        print("请先运行 python3 scripts/p0_setup.py")
        sys.exit(1)

    task = orch.create_task_from_path(str(DEFAULT_TENDER))
    print(f"任务: {task.id}")

    orch.parse_tender(task.id)
    print("✓ 读标完成")

    scoring = orch.score_tender(task.id, domain="general", use_history_match=True)
    print(f"✓ 评分（以标写标）: {scoring['total_score']}/{scoring['max_score']}")

    outline = orch.generate_outline(task.id)
    print(f"✓ 大纲: {outline['total_sections']} 节, 就绪 {outline['ready_sections']}, 缺口 {outline['gap_sections']}")

    checklist = orch.business_checklist(task.id)
    print(f"✓ 商务清单完成率: {checklist['summary']['completion_rate']*100:.0f}%")

    risk = orch.risk_review(task.id)
    print(f"✓ 风险审查: {'通过' if risk['passed'] else '未通过'} ({risk['risk_level']})")

    packages = orch.list_historical_packages(task.id)
    print(f"✓ 历史标书包: {len(packages['packages'])} 套")

    orch.confirm_score(task.id, approved=True)
    req_id = scoring["items"][0]["requirement"]["id"]
    chapter = orch.generate_chapter(task.id, req_id, output_mode="hybrid")
    print(f"✓ 单章节生成: {chapter['title']} → {chapter['path']}")

    print("\nP4 验证通过")
    print(json.dumps({
        "task_id": task.id,
        "outline_sections": outline["total_sections"],
        "risk_passed": risk["passed"],
        "chapter": chapter["path"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
