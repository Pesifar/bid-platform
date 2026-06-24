"""合同案例证据链：闭环证明材料编排"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.models.entities import MaterialAsset
from app.schemas.bid import MatchedAsset, ScoringItem
from app.services.image_library import ImageLibrary


# 证据链标准步骤（可按行业扩展）
DEFAULT_CHAIN_STEPS = [
    {"id": "cover", "name": "合同首页/项目名称", "keywords": ["项目", "合同", "名称"]},
    {"id": "amount", "name": "合同金额页", "keywords": ["金额", "万元", "总价"]},
    {"id": "role", "name": "岗位/服务内容页", "keywords": ["岗位", "运维", "服务", "人员"]},
    {"id": "signature", "name": "签字盖章页", "keywords": ["签字", "盖章", "授权"]},
    {"id": "acceptance", "name": "验收/结算证明", "keywords": ["验收", "结算", "证明"]},
]


@dataclass
class EvidenceStep:
    step_id: str
    name: str
    satisfied: bool
    source_text: str = ""
    image_path: Optional[str] = None
    file_path: Optional[str] = None
    gap_reason: Optional[str] = None


@dataclass
class EvidenceChainResult:
    requirement_title: str
    case_title: str
    case_file: Optional[str]
    mode: str  # reference | embed_pages
    steps: List[EvidenceStep] = field(default_factory=list)
    complete: bool = False
    completion_rate: float = 0.0


class EvidenceChainService:
    """为案例/合同类评分项构建证据链"""

    def __init__(self, db: Session):
        self.db = db
        self.images = ImageLibrary(db)

    def build_for_item(
        self,
        item: ScoringItem,
        mode: str = "reference",
        domain: str = "general",
    ) -> EvidenceChainResult:
        if not item.matched_assets:
            return EvidenceChainResult(
                requirement_title=item.requirement.title,
                case_title="",
                case_file=None,
                mode=mode,
                steps=[],
                complete=False,
                completion_rate=0.0,
            )

        primary = item.matched_assets[0]
        case_asset = self._load_asset(primary.asset_id)
        case_text = primary.chunk_text or ""
        if case_asset and case_asset.file_path:
            try:
                from app.knowledge.parser import DocumentParser

                if Path(case_asset.file_path).suffix.lower() in (".docx", ".doc", ".pdf"):
                    parsed = DocumentParser().parse_file(case_asset.file_path)
                    case_text = parsed.full_text
            except Exception:
                pass

        steps: List[EvidenceStep] = []
        for step_def in DEFAULT_CHAIN_STEPS:
            step = self._build_step(step_def, case_text, case_asset, mode, domain, item)
            steps.append(step)

        satisfied_count = sum(1 for s in steps if s.satisfied)
        rate = satisfied_count / len(steps) if steps else 0.0

        return EvidenceChainResult(
            requirement_title=item.requirement.title,
            case_title=primary.title,
            case_file=primary.file_path,
            mode=mode,
            steps=steps,
            complete=rate >= 0.6,
            completion_rate=round(rate, 3),
        )

    def build_all(
        self,
        items: List[ScoringItem],
        mode: str = "reference",
        domain: str = "general",
    ) -> List[EvidenceChainResult]:
        results = []
        for item in items:
            combined = f"{item.requirement.title} {item.requirement.description}"
            if any(k in combined for k in ("案例", "业绩", "合同", "同类项目")):
                results.append(self.build_for_item(item, mode=mode, domain=domain))
        return results

    def format_as_text(self, chain: EvidenceChainResult) -> str:
        lines = [
            f"【证据链】{chain.requirement_title}",
            f"案例：{chain.case_title}",
            f"文件：{chain.case_file or '无'}",
            f"完整度：{chain.completion_rate:.0%}（{'闭环' if chain.complete else '待补充'}）",
            "",
        ]
        for i, step in enumerate(chain.steps, 1):
            status = "✓" if step.satisfied else "✗"
            lines.append(f"{i}. {status} {step.name}")
            if step.source_text:
                lines.append(f"   文本依据：{step.source_text[:120]}")
            if step.image_path and chain.mode == "embed_pages":
                lines.append(f"   附图：{step.image_path}")
            elif step.file_path and chain.mode == "reference":
                lines.append(f"   引用：{step.file_path}")
            if step.gap_reason:
                lines.append(f"   ⚠ {step.gap_reason}")
        return "\n".join(lines)

    def _build_step(
        self,
        step_def: dict,
        case_text: str,
        case_asset: Optional[MaterialAsset],
        mode: str,
        domain: str,
        item: ScoringItem,
    ) -> EvidenceStep:
        keywords = step_def["keywords"]
        hit = any(kw in case_text for kw in keywords)
        source_snippet = ""
        for kw in keywords:
            if kw in case_text:
                idx = case_text.find(kw)
                source_snippet = case_text[max(0, idx - 20) : idx + 80].strip()
                break

        image_path = None
        file_path = case_asset.file_path if case_asset else None

        if hit and mode == "embed_pages":
            imgs = self.images.match_for_requirement(
                step_def["name"], " ".join(keywords), domain=domain
            )
            for img in imgs:
                meta = img.metadata_json or {}
                if meta.get("image_type") == "contract_page" or step_def["id"] in (
                    "amount",
                    "signature",
                ):
                    image_path = img.file_path
                    break
            if not image_path and imgs:
                image_path = imgs[0].file_path

        return EvidenceStep(
            step_id=step_def["id"],
            name=step_def["name"],
            satisfied=hit or bool(image_path),
            source_text=source_snippet,
            image_path=image_path if mode == "embed_pages" else None,
            file_path=file_path if mode == "reference" else None,
            gap_reason=None if (hit or image_path) else "未找到对应证明材料",
        )

    def _load_asset(self, asset_id: str) -> Optional[MaterialAsset]:
        return self.db.query(MaterialAsset).filter(MaterialAsset.id == asset_id).first()
