"""Word 投标文件生成：P3 支持图片嵌入、证据链、招标模板填充"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor

from app.schemas.bid import BidModule, ScoringItem
from app.services.content_resolver import ContentResolver
from app.services.evidence_chain import EvidenceChainResult, EvidenceChainService
from app.services.image_library import ImageLibrary
from app.services.template_filler import TemplateFiller


MODULE_TITLES = {
    BidModule.BUSINESS: "商务投标文件",
    BidModule.TECHNICAL: "技术投标文件",
}

MODULE_ORDER = [BidModule.BUSINESS, BidModule.TECHNICAL]


@dataclass
class SectionContext:
    title: str
    score: Optional[float]
    satisfied: bool
    content: str
    gap_reason: Optional[str] = None
    match_confidence: float = 0.0
    source_paths: List[str] = field(default_factory=list)
    image_paths: List[str] = field(default_factory=list)
    evidence_chain: Optional[EvidenceChainResult] = None


@dataclass
class ModuleOutput:
    module: BidModule
    output_path: str
    sections: List[SectionContext]
    item_count: int = 0
    gap_count: int = 0


class WordGenerator:
    def __init__(
        self,
        content_resolver: Optional[ContentResolver] = None,
        image_library: Optional[ImageLibrary] = None,
        evidence_service: Optional[EvidenceChainService] = None,
    ):
        self.resolver = content_resolver or ContentResolver()
        self.images = image_library
        self.evidence = evidence_service
        self.template_filler = TemplateFiller()

    def generate_module(
        self,
        *,
        module: BidModule,
        items: List[ScoringItem],
        template_path: Optional[str],
        tender_template_path: Optional[str],
        output_dir: str,
        output_mode: str = "hybrid",
        project_name: str = "投标项目",
        use_tender_template: bool = False,
        evidence_mode: str = "reference",
        include_images: bool = True,
        domain: str = "general",
    ) -> ModuleOutput:
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        outfile = Path(output_dir) / f"{module.value}_draft.docx"
        module_items = [i for i in items if self._belongs_to_module(i, module)]

        sections = [
            self._item_to_section(
                item,
                output_mode,
                module,
                evidence_mode=evidence_mode,
                include_images=include_images,
                domain=domain,
            )
            for item in module_items
        ]
        gap_count = sum(1 for s in sections if not s.satisfied)

        if use_tender_template and tender_template_path and Path(tender_template_path).exists():
            self.template_filler.fill_from_tender_template(
                tender_template_path, str(outfile), sections, project_name
            )
        elif template_path and Path(template_path).exists():
            self.template_filler.fill_standard_template(
                template_path,
                str(outfile),
                project_name,
                MODULE_TITLES.get(module, module.value),
                sections,
            )
        else:
            self._fill_document(outfile, sections, module, project_name)

        return ModuleOutput(
            module=module,
            output_path=str(outfile.resolve()),
            sections=sections,
            item_count=len(sections),
            gap_count=gap_count,
        )

    def merge_modules(
        self,
        module_outputs: List[ModuleOutput],
        output_path: str,
        project_name: str = "投标项目",
    ) -> str:
        ordered = sorted(
            module_outputs,
            key=lambda m: MODULE_ORDER.index(m.module) if m.module in MODULE_ORDER else 99,
        )
        merged = Document()
        self._add_cover(merged, project_name)
        merged.add_heading("目  录", level=1)
        for mod in ordered:
            merged.add_paragraph(
                f"{MODULE_TITLES.get(mod.module, mod.module.value)} …… {mod.item_count} 节"
            )
        merged.add_page_break()

        for i, mod_out in enumerate(ordered):
            if i > 0:
                merged.add_page_break()
            src = Document(mod_out.output_path)
            for element in src.element.body:
                merged.element.body.append(deepcopy(element))

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        merged.save(str(out))
        return str(out.resolve())

    def _belongs_to_module(self, item: ScoringItem, module: BidModule) -> bool:
        section = item.requirement.section
        if module == BidModule.BUSINESS:
            return section in {"商务", "资格", "资质", "案例"}
        return section in {"技术", "方案", "人员"}

    def _item_to_section(
        self,
        item: ScoringItem,
        output_mode: str,
        module: BidModule,
        evidence_mode: str = "reference",
        include_images: bool = True,
        domain: str = "general",
    ) -> SectionContext:
        mode = self._effective_mode(output_mode, item)
        source_paths = [a.file_path for a in item.matched_assets if a.file_path]
        image_paths: List[str] = []
        evidence_result: Optional[EvidenceChainResult] = None

        combined = f"{item.requirement.title} {item.requirement.description}"
        is_case = any(k in combined for k in ("案例", "业绩", "合同", "同类项目"))

        if is_case and self.evidence:
            evidence_result = self.evidence.build_for_item(
                item, mode=evidence_mode, domain=domain
            )

        if include_images and self.images:
            for img in self.images.match_for_requirement(
                item.requirement.title, item.requirement.description, domain=domain
            ):
                if img.file_path:
                    image_paths.append(img.file_path)

        if evidence_result:
            content = self.evidence.format_as_text(evidence_result)
            if evidence_mode == "embed_pages":
                for step in evidence_result.steps:
                    if step.image_path:
                        image_paths.append(step.image_path)
        elif mode == "embed_content" and item.matched_assets:
            content = self.resolver.resolve_assets(item.matched_assets)
        elif mode == "path_reference" and item.matched_assets:
            lines = []
            for a in item.matched_assets:
                path = a.file_path or a.title
                lines.append(
                    f"【素材】{a.title}\n  路径：{path}\n  匹配置信度：{a.confidence:.0%}"
                )
            content = "\n\n".join(lines)
        elif item.matched_assets:
            embed_assets = [a for a in item.matched_assets if a.match_type in ("vector", "case")]
            path_assets = [a for a in item.matched_assets if a.match_type not in ("vector", "case")]
            blocks: List[str] = []
            if embed_assets:
                blocks.append(self.resolver.resolve_assets(embed_assets))
            for a in path_assets:
                blocks.append(f"【附件引用】{a.title} → {a.file_path or a.title}")
            content = "\n\n".join(blocks) if blocks else "【待补充】未匹配到素材"
        else:
            content = f"【待补充】{item.gap_reason or '未匹配到素材'}"

        return SectionContext(
            title=item.requirement.title,
            score=item.requirement.score,
            satisfied=item.satisfied,
            content=content,
            gap_reason=item.gap_reason,
            match_confidence=item.match_confidence,
            source_paths=source_paths,
            image_paths=list(dict.fromkeys(image_paths)),
            evidence_chain=evidence_result,
        )

    def _effective_mode(self, output_mode: str, item: ScoringItem) -> str:
        if output_mode in ("embed_content", "path_reference"):
            return output_mode
        section = item.requirement.section
        if section in {"技术", "方案", "人员"}:
            return "embed_content"
        return "path_reference"

    def _fill_document(
        self,
        outfile: Path,
        sections: List[SectionContext],
        module: BidModule,
        project_name: str,
    ):
        doc = Document()
        title = MODULE_TITLES.get(module, module.value)
        h = doc.add_heading(title, level=0)
        h.alignment = WD_ALIGN_PARAGRAPH.CENTER

        meta = doc.add_paragraph()
        meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = meta.add_run(
            f"项目名称：{project_name}\n生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}"
        )
        run.font.size = Pt(10)
        run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

        if not sections:
            doc.add_paragraph("（本模块暂无匹配评分项）")
        else:
            for idx, sec in enumerate(sections, 1):
                self._add_section(doc, idx, sec)
        doc.save(str(outfile))

    def _add_section(self, doc: Document, index: int, sec: SectionContext):
        doc.add_heading(f"{index}. {sec.title}", level=1)
        status = "✓ 已匹配" if sec.satisfied else "✗ 待补充"
        info = doc.add_paragraph()
        score_txt = f"分值：{sec.score}" if sec.score is not None else "资格/必答项"
        info.add_run(
            f"{status}  |  {score_txt}  |  置信度：{sec.match_confidence:.0%}"
        ).font.size = Pt(9)

        for para in sec.content.split("\n"):
            if para.strip():
                doc.add_paragraph(para.strip())

        for img_path in sec.image_paths:
            if Path(img_path).exists():
                try:
                    doc.add_paragraph(f"附图：{Path(img_path).name}")
                    doc.add_picture(img_path, width=Inches(5.5))
                except Exception:
                    doc.add_paragraph(f"【图片】{img_path}")

        if sec.evidence_chain and not sec.evidence_chain.complete:
            warn = doc.add_paragraph()
            run = warn.add_run(
                f"⚠ 证据链完整度 {sec.evidence_chain.completion_rate:.0%}，需人工补充"
            )
            run.font.color.rgb = RGBColor(0xCC, 0x00, 0x00)
            run.font.size = Pt(9)
        elif not sec.satisfied and sec.gap_reason:
            warn = doc.add_paragraph()
            run = warn.add_run(f"⚠ {sec.gap_reason}")
            run.font.color.rgb = RGBColor(0xCC, 0x00, 0x00)
            run.font.size = Pt(9)

        doc.add_paragraph("")

    def _add_cover(self, doc: Document, project_name: str):
        doc.add_heading("投 标 文 件", level=0).alignment = WD_ALIGN_PARAGRAPH.CENTER
        p = doc.add_paragraph(project_name)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        sub = doc.add_paragraph(
            f"（初稿 · {datetime.now().strftime('%Y年%m月%d日')} · 待人工审校）"
        )
        sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
        doc.add_page_break()
