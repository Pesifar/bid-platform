#!/usr/bin/env python3
"""P0 初始化：创建目录、生成示例素材、入库、验证检索"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# 确保可导入 app
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from docx import Document

from app.db import SessionLocal, init_db
from app.services.knowledge_pipeline import KnowledgePipeline


def _write_docx(path: Path, title: str, sections: list[tuple[str, str]]):
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.add_heading(title, level=0)
    for heading, body in sections:
        doc.add_heading(heading, level=1)
        for para in body.strip().split("\n"):
            doc.add_paragraph(para)
    doc.save(str(path))


def seed_sample_data(data_dir: Path) -> dict:
    """生成 P0 演示用素材 + 3 套历史标书包"""
    materials = data_dir / "materials"
    solutions = data_dir / "solutions"
    cases = data_dir / "cases"
    historical = data_dir / "historical_bids"

    _write_docx(
        materials / "公司营业执照.docx",
        "营业执照",
        [
            ("基本信息", "公司名称：示例科技有限公司\n注册资本：2000万元人民币\n注册地址：深圳市南山区科技园"),
            ("经营范围", "信息技术服务、软件开发、系统集成、技术咨询"),
        ],
    )
    _write_docx(
        materials / "2023年度财务报表.docx",
        "2023年度审计报告",
        [
            ("资产状况", "公司2023年度总资产达5.2亿元，净资产2.1亿元。"),
            ("收入情况", "2023年度营业收入3.8亿元，净利润4200万元。"),
        ],
    )
    _write_docx(
        materials / "纳税证明.docx",
        "纳税证明",
        [("纳税记录", "公司近三年依法纳税，2023年度纳税总额1260万元。")],
    )
    _write_docx(
        materials / "社保证明.docx",
        "社会保险参保证明",
        [("参保人数", "公司在深圳参保员工386人，依法缴纳五险一金。")],
    )
    _write_docx(
        materials / "ISO27001资质证书.docx",
        "信息安全管理体系认证",
        [("认证信息", "公司通过ISO27001:2013信息安全管理体系认证，证书有效期至2027年。")],
    )

    _write_docx(
        solutions / "人力驻场服务方案.docx",
        "人力驻场服务方案",
        [
            ("1. 人员招聘", "建立专项招聘通道，7个工作日内完成简历筛选，15个工作日内完成面试录用。"),
            ("2. 人员进场", "录用人员3个工作日内完成入职手续，5个工作日内到岗。"),
            ("3. 培训体系", "新员工入职培训不少于40学时，包含安全、技能、客户规范三方面。"),
            ("4. 考勤管理", "采用数字化考勤系统，支持驻场人员GPS打卡与异常预警。"),
            ("5. 信息安全", "所有驻场人员签署保密协议，通过信息安全培训考核后方可上岗。"),
        ],
    )
    _write_docx(
        solutions / "信息安全保障方案.docx",
        "信息安全保障方案",
        [
            ("安全组织", "设立信息安全领导小组，配备专职安全管理员。"),
            ("等保建设", "按照等保2.0三级要求建设安全体系。"),
            ("应急响应", "建立7x24安全监控与应急响应机制，故障30分钟内响应。"),
        ],
    )
    _write_docx(
        solutions / "ITO运维服务方案.docx",
        "ITO运维服务方案",
        [
            ("服务范围", "涵盖基础设施运维、应用系统运维、数据库运维。"),
            ("SLA承诺", "核心系统可用性99.9%，一般故障4小时内恢复。"),
            ("运维团队", "配备高级运维工程师5名、中级运维工程师15名。"),
        ],
    )

    _write_docx(
        cases / "腾讯云运维项目合同案例.docx",
        "腾讯云运维服务合同（案例）",
        [
            ("项目概述", "为腾讯云提供驻场运维服务，合同金额1280万元，服务期三年。"),
            ("岗位证明", "合同约定运维岗20人，含高级运维工程师和值班工程师。"),
            ("验收情况", "项目已验收合格，获客户优秀服务商评价。"),
        ],
    )

    # 3 套历史标书包
    packages = [
        ("bid-001-政务云", "政务云平台运维服务"),
        ("bid-002-金融", "金融数据中心运维"),
        ("bid-003-能源", "能源行业信息化运维"),
    ]
    for folder, project in packages:
        pkg = historical / folder
        _write_docx(
            pkg / "招标文件.docx",
            f"{project}招标文件",
            [
                ("评分标准", "技术方案40分，商务资质30分，案例业绩20分，服务承诺10分。"),
                ("资格要求", "注册资本不少于1000万，具有ISO27001认证，近三年有同类项目案例。"),
                ("人员要求", "项目经理1名，高级运维工程师不少于3名，驻场人员不少于10名。"),
            ],
        )
        _write_docx(
            pkg / "评分表.docx",
            f"{project}评分表",
            [
                ("技术评分", "方案完整性15分，人员配置15分，安全保障10分。"),
                ("商务评分", "资质证书10分，财务状况10分，纳税记录10分。"),
            ],
        )
        _write_docx(
            pkg / "投标文件.docx",
            f"{project}投标文件",
            [
                ("技术方案", "采用公司标准ITO运维方案和人力驻场方案。"),
                ("商务资质", "附营业执照、财务报表、ISO27001证书、纳税及社保证明。"),
                ("案例业绩", "附腾讯云运维项目合同关键页作为业绩证明。"),
            ],
        )

    return {
        "materials": len(list(materials.glob("*.docx"))),
        "solutions": len(list(solutions.glob("*.docx"))),
        "cases": len(list(cases.glob("*.docx"))),
        "historical_packages": len(packages),
    }


def run_ingest(data_dir: Path) -> dict:
    db = SessionLocal()
    pipeline = KnowledgePipeline(db)
    results = {}

    for name, sub, auto in [
        ("materials", "materials", False),
        ("solutions", "solutions", False),
        ("cases", "cases", False),
        ("historical", "historical_bids", True),
    ]:
        path = data_dir / sub
        if not path.exists():
            continue
        if auto:
            job_id = pipeline.ingest_historical_packages(str(path.resolve()))
        else:
            from app.schemas.bid import MaterialCategory

            cat = MaterialCategory.MATERIAL if sub == "materials" else (
                MaterialCategory.SOLUTION if sub == "solutions" else MaterialCategory.CASE
            )
            job_id = pipeline.start_ingest(str(path.resolve()), cat)
        pipeline.run_ingest(job_id)
        results[name] = pipeline.get_status(job_id).model_dump()

    results["stats"] = pipeline.get_stats()
    db.close()
    return results


def run_search_tests(data_dir: Path) -> list[dict]:
    db = SessionLocal()
    pipeline = KnowledgePipeline(db)
    queries = [
        ("营业执照 注册资本", None),
        ("驻场人员招聘进场", "solution"),
        ("ISO27001 信息安全", "material"),
        ("腾讯云 运维 合同案例", "case"),
        ("等保 应急响应", None),
    ]
    from app.schemas.bid import MaterialCategory

    results = []
    for q, cat_name in queries:
        cat = MaterialCategory(cat_name) if cat_name else None
        hits = pipeline.search(q, category=cat, top_k=3)
        results.append({
            "query": q,
            "hits": [h.model_dump() for h in hits],
        })
    db.close()
    return results


def main():
    parser = argparse.ArgumentParser(description="P0 知识库基座初始化")
    parser.add_argument("--data-dir", default=str(ROOT / "data"))
    parser.add_argument("--skip-seed", action="store_true")
    parser.add_argument("--skip-ingest", action="store_true")
    parser.add_argument("--search-only", action="store_true")
    args = parser.parse_args()

    data_dir = Path(args.data_dir).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)

    print("==> 初始化数据库")
    init_db()

    if not args.search_only:
        if not args.skip_seed:
            print("==> 生成示例素材")
            seed_info = seed_sample_data(data_dir)
            print(json.dumps(seed_info, ensure_ascii=False, indent=2))

        if not args.skip_ingest:
            print("==> 入库（盘点→解析→清洗→元数据→切片→索引）")
            ingest_info = run_ingest(data_dir)
            print(json.dumps(ingest_info, ensure_ascii=False, indent=2))

    print("==> 检索验证")
    search_info = run_search_tests(data_dir)
    print(json.dumps(search_info, ensure_ascii=False, indent=2))
    print("\n✅ P0 完成")


if __name__ == "__main__":
    main()
