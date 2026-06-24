#!/usr/bin/env python3
"""P1 验证：读标 + 评分预评估端到端测试"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.db import SessionLocal, init_db
from app.services.bid_orchestrator import BidOrchestrator


DEFAULT_TENDER = ROOT / "data/historical_bids/bid-001-政务云/招标文件.docx"


def run_p1(tender_path: Path, domain: str = "general") -> dict:
    init_db()
    db = SessionLocal()
    orchestrator = BidOrchestrator(db)

    print(f"==> 创建任务: {tender_path.name}")
    task = orchestrator.create_task_from_path(str(tender_path))
    print(f"    task_id: {task.id}")

    print("==> 读标 + 评分预评估")
    result = orchestrator.parse_and_score(task.id, domain=domain)

    print("==> 决策摘要")
    summary = orchestrator.scorer.get_summary(task.id)
    print(json.dumps(summary.model_dump(), ensure_ascii=False, indent=2))

    print("==> 模拟人工确认")
    confirm = orchestrator.confirm_score(task.id, approved=summary.recommend_bid)
    print(json.dumps(confirm, ensure_ascii=False, indent=2))

    db.close()
    return {
        "task_id": task.id,
        "parse_mode": result["parse"].get("parse_mode"),
        "requirement_count": len(result["parse"].get("requirements", [])),
        "summary": summary.model_dump(),
        "confirmed": confirm,
    }


def main():
    parser = argparse.ArgumentParser(description="P1 读标+评分验证")
    parser.add_argument("--tender", default=str(DEFAULT_TENDER), help="招标文件路径")
    parser.add_argument("--domain", default="general")
    args = parser.parse_args()

    tender = Path(args.tender).resolve()
    if not tender.exists():
        print(f"招标文件不存在: {tender}")
        print("请先运行: python3 scripts/p0_setup.py")
        sys.exit(1)

    output = run_p1(tender, domain=args.domain)
    print("\n==> 评分明细（前5项）")
    for item in output["summary"].get("section_scores", []):
        print(f"  [{item['section']}] {item['estimated_score']}/{item['max_score']}")

    print("\n✅ P1 完成")
    print(json.dumps(
        {
            "task_id": output["task_id"],
            "parse_mode": output["parse_mode"],
            "requirements": output["requirement_count"],
            "recommend": output["summary"]["recommend_bid"],
            "score": f"{output['summary']['total_score']}/{output['summary']['max_score']}",
        },
        ensure_ascii=False,
        indent=2,
    ))


if __name__ == "__main__":
    main()
