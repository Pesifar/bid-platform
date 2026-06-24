#!/usr/bin/env python3
"""P2 验证：读标 → 评分 → 确认 → 分模块生成 Word → 合并下载"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.db import SessionLocal, init_db
from app.schemas.bid import BidModule
from app.services.bid_orchestrator import BidOrchestrator

DEFAULT_TENDER = ROOT / "data/historical_bids/bid-001-政务云/招标文件.docx"


def run_p2(
    tender_path: Path,
    domain: str = "general",
    output_mode: str = "hybrid",
    force_confirm: bool = True,
) -> dict:
    init_db()
    db = SessionLocal()
    orch = BidOrchestrator(db)

    print(f"==> [P1] 创建任务并读标评分: {tender_path.name}")
    task = orch.create_task_from_path(str(tender_path))
    orch.parse_and_score(task.id, domain=domain)

    summary = orch.scorer.get_summary(task.id)
    print(f"    预估得分: {summary.total_score}/{summary.max_score}")
    print(f"    建议投标: {summary.recommend_bid} — {summary.recommend_reason}")

    print("==> [P1] 人工确认")
    approved = force_confirm or summary.recommend_bid
    confirm = orch.confirm_score(
        task.id,
        approved=approved,
        comment="P2 测试确认，进入标书编制" if approved else "评分不足，测试否决",
    )
    if not confirm.get("approved"):
        db.close()
        return {"task_id": task.id, "confirmed": False, "confirm": confirm}

    print(f"==> [P2] 分模块生成 Word（mode={output_mode}）")
    gen_result = orch.generate_bid(
        task.id,
        modules=[BidModule.BUSINESS, BidModule.TECHNICAL],
        output_mode=output_mode,
    )

    merged = Path(gen_result["merged"])
    business = next(
        (m["path"] for m in gen_result.get("modules", []) if m["module"] == "business"),
        None,
    )
    technical = next(
        (m["path"] for m in gen_result.get("modules", []) if m["module"] == "technical"),
        None,
    )

    print(f"    商务模块: {business}")
    print(f"    技术模块: {technical}")
    print(f"    合并初稿: {merged}")
    print(f"    待补充项: {gen_result.get('total_gaps', 0)}")

    for p in [merged, business, technical]:
        if p and not Path(p).exists():
            raise FileNotFoundError(f"生成文件不存在: {p}")

    db.close()
    return {
        "task_id": task.id,
        "confirmed": True,
        "summary": summary.model_dump(),
        "generation": gen_result,
        "files": {
            "merged": str(merged),
            "business": business,
            "technical": technical,
        },
    }


def main():
    parser = argparse.ArgumentParser(description="P2 投标文件生成验证")
    parser.add_argument("--tender", default=str(DEFAULT_TENDER))
    parser.add_argument("--domain", default="general")
    parser.add_argument(
        "--output-mode",
        default="hybrid",
        choices=["hybrid", "embed_content", "path_reference"],
    )
    parser.add_argument(
        "--no-force-confirm",
        action="store_true",
        help="评分不达标时不强制确认",
    )
    args = parser.parse_args()

    tender = Path(args.tender).resolve()
    if not tender.exists():
        print(f"招标文件不存在: {tender}\n请先运行: python3 scripts/p0_setup.py")
        sys.exit(1)

    result = run_p2(
        tender,
        domain=args.domain,
        output_mode=args.output_mode,
        force_confirm=not args.no_force_confirm,
    )

    if not result.get("confirmed"):
        print("\n⚠ 未确认投标，跳过生成")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(0)

    print("\n✅ P2 完成")
    print(json.dumps(
        {
            "task_id": result["task_id"],
            "merged": result["files"]["merged"],
            "total_gaps": result["generation"].get("total_gaps"),
            "output_mode": args.output_mode,
        },
        ensure_ascii=False,
        indent=2,
    ))


if __name__ == "__main__":
    main()
