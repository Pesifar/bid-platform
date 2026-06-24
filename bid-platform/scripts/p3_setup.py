#!/usr/bin/env python3
"""P3 验证：图片库 + 行业专项 + 证据链 + 招标模板 → 生成投标文件"""

from __future__ import annotations

import argparse
import base64
import json
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from docx import Document

from app.db import SessionLocal, init_db
from app.schemas.bid import BidModule, MaterialCategory
from app.services.bid_orchestrator import BidOrchestrator
from app.services.image_library import ImageLibrary
from app.services.knowledge_pipeline import KnowledgePipeline
from app.services.template_filler import TemplateFiller

DEFAULT_TENDER = ROOT / "data/historical_bids/bid-001-政务云/招标文件.docx"


def _write_png(path: Path, width: int, height: int, rgb=(210, 225, 240)):
    """生成纯色占位 PNG（无 Pillow 依赖）"""
    path.parent.mkdir(parents=True, exist_ok=True)

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = b""
    row = b"\x00" + bytes(rgb) * width
    for _ in range(height):
        raw += row
    compressed = zlib.compress(raw, 9)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")
    path.write_bytes(png)


def _write_docx(path: Path, title: str, sections: list[tuple[str, str]]):
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.add_heading(title, level=0)
    for h, body in sections:
        doc.add_heading(h, level=1)
        for line in body.strip().split("\n"):
            doc.add_paragraph(line)
    doc.save(str(path))


def seed_p3_data(data_dir: Path) -> dict:
    images = data_dir / "images"
    energy = data_dir / "solutions" / "energy"
    finance = data_dir / "solutions" / "finance"
    templates = data_dir / "templates"

    _write_png(images / "社保缴费截图.png", 640, 400, (200, 230, 255))
    _write_png(images / "办公场地照片.png", 640, 400, (220, 220, 200))
    _write_png(images / "合同关键页-金额.png", 640, 400, (255, 240, 210))
    _write_png(images / "合同关键页-签字盖章.png", 640, 400, (240, 220, 220))

    _write_docx(
        energy / "南网能源运维专项方案.docx",
        "南网能源行业运维专项方案",
        [
            ("行业背景", "针对电网能源行业特点，提供安全合规的驻场运维服务。"),
            ("南网标准", "符合南方电网信息安全与运维管理规范。"),
            ("应急保障", "建立能源行业专属应急响应机制，30分钟响应。"),
        ],
    )
    _write_docx(
        finance / "金融数据中心运维方案.docx",
        "金融数据中心运维专项方案",
        [
            ("合规要求", "满足金融行业等保三级与银监会相关规定。"),
            ("双活架构", "支持金融数据中心双活运维与容灾演练。"),
            ("审计配合", "提供完整运维日志与审计报告。"),
        ],
    )

    TemplateFiller().ensure_standard_template(templates)

    return {
        "images": len(list(images.glob("*.png"))),
        "energy_solutions": len(list(energy.glob("*.docx"))),
        "finance_solutions": len(list(finance.glob("*.docx"))),
        "template": str(templates / "standard_bid_template.docx"),
    }


def ingest_p3_assets(data_dir: Path):
    db = SessionLocal()
    pipeline = KnowledgePipeline(db)
    lib = ImageLibrary(db)

    for sub, cat in [
        ("solutions/energy", MaterialCategory.SOLUTION),
        ("solutions/finance", MaterialCategory.SOLUTION),
    ]:
        path = data_dir / sub
        if path.exists():
            domain = "energy" if "energy" in sub else "finance"
            job_id = pipeline.start_ingest(str(path.resolve()), cat)
            pipeline.run_ingest(job_id)

    img_dir = data_dir / "images"
    type_map = {
        "社保": ("social_security", True),
        "办公场地": ("site_photo", False),
        "合同关键页-金额": ("contract_page", False),
        "合同关键页-签字": ("contract_page", False),
    }
    for img in img_dir.glob("*.png"):
        img_type, fresh = "general", False
        for key, (t, f) in type_map.items():
            if key in img.stem:
                img_type, fresh = t, f
                break
        lib.register_file(img, image_type=img_type, requires_fresh=fresh)

    db.close()


def run_p3(tender_path: Path, evidence_mode: str = "embed_pages") -> dict:
    init_db()
    data_dir = ROOT / "data"

    print("==> [P3] 种子数据")
    seed_info = seed_p3_data(data_dir)
    print(json.dumps(seed_info, ensure_ascii=False, indent=2))

    print("==> [P3] 入库行业方案与图片")
    ingest_p3_assets(data_dir)

    db = SessionLocal()
    orch = BidOrchestrator(db)

    print(f"==> [P1] 读标评分: {tender_path.name}")
    task = orch.create_task_from_path(str(tender_path))
    orch.parse_tender(task.id, auto_detect_domain=True)
    detected = orch.detect_domain(task.id)
    print(f"    识别行业: {detected}")

    domain = detected["domain"]
    orch.score_tender(task.id, domain=domain)
    orch.confirm_score(task.id, approved=True, comment="P3 测试确认")

    print(f"==> [P3] 生成投标文件 evidence_mode={evidence_mode}")
    gen = orch.generate_bid(
        task.id,
        modules=[BidModule.BUSINESS, BidModule.TECHNICAL],
        output_mode="hybrid",
        evidence_mode=evidence_mode,
        include_images=True,
        use_tender_template=True,
        domain=domain,
    )

    output = orch.get_output(task.id)
    db.close()

    return {
        "task_id": task.id,
        "domain": domain,
        "generation": gen,
        "output": output,
    }


def main():
    parser = argparse.ArgumentParser(description="P3 全功能验证")
    parser.add_argument("--tender", default=str(DEFAULT_TENDER))
    parser.add_argument("--evidence-mode", default="embed_pages", choices=["reference", "embed_pages"])
    args = parser.parse_args()

    tender = Path(args.tender).resolve()
    if not tender.exists():
        print("请先运行 python3 scripts/p0_setup.py")
        sys.exit(1)

    result = run_p3(tender, evidence_mode=args.evidence_mode)

    print("\n==> 证据链")
    for chain in result["generation"].get("evidence_chains", []):
        print(
            f"  - {chain['requirement']}: {chain['completion_rate']:.0%} "
            f"({'闭环' if chain['complete'] else '待补'})"
        )

    print("\n✅ P3 完成")
    print(json.dumps(
        {
            "task_id": result["task_id"],
            "domain": result["domain"],
            "merged": result["generation"].get("merged"),
            "evidence_chains": len(result["generation"].get("evidence_chains", [])),
        },
        ensure_ascii=False,
        indent=2,
    ))


if __name__ == "__main__":
    main()
