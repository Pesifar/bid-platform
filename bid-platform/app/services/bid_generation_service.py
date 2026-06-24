"""P3 投标文件生成：行业专项 + 证据链 + 图片 + 招标模板"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Optional

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.entities import BidTask
from app.schemas.bid import BidModule, ScoringItem, ScoringResult
from app.services.content_resolver import ContentResolver
from app.services.document_fetcher import DocumentFetcher
from app.services.evidence_chain import EvidenceChainService
from app.services.image_library import ImageLibrary
from app.services.template_filler import TemplateFiller
from app.services.word_generator import MODULE_ORDER, ModuleOutput, WordGenerator

settings = get_settings()


class BidGenerationService:
    def __init__(self, db: Session):
        self.db = db
        self.resolver = ContentResolver(db)
        self.images = ImageLibrary(db)
        self.evidence = EvidenceChainService(db)
        self.generator = WordGenerator(self.resolver, self.images, self.evidence)
        self.template_filler = TemplateFiller()
        self.fetcher = DocumentFetcher()

    def output_dir(self, task_id: str) -> Path:
        base = Path(settings.data_dir) / "outputs" / task_id
        base.mkdir(parents=True, exist_ok=True)
        return base

    def generate(
        self,
        task: BidTask,
        modules: Optional[List[BidModule]] = None,
        output_mode: str = "hybrid",
        evidence_mode: str = "reference",
        include_images: bool = True,
        use_tender_template: bool = False,
        use_standard_template: bool = False,
        domain: Optional[str] = None,
    ) -> dict:
        if not task.scoring_result:
            raise ValueError("请先完成评分预评估")

        modules = modules or [BidModule.BUSINESS, BidModule.TECHNICAL]
        scoring = ScoringResult(**task.scoring_result)
        items = [ScoringItem(**i) for i in scoring.model_dump()["items"]]
        active_domain = domain or task.domain or "general"

        project_name = self._project_name(task)
        out_dir = self.output_dir(task.id)

        template_path = None
        tender_template_path = None
        if use_standard_template:
            template_path = self.template_filler.ensure_standard_template(
                Path(settings.data_dir) / "templates"
            )
        if use_tender_template:
            tender_template_path = self._tender_file_path(task)

        module_outputs = self._generate_parallel(
            modules=modules,
            items=items,
            output_dir=str(out_dir),
            output_mode=output_mode,
            project_name=project_name,
            template_path=template_path,
            tender_template_path=tender_template_path,
            use_tender_template=use_tender_template,
            evidence_mode=evidence_mode,
            include_images=include_images,
            domain=active_domain,
        )

        merged_path = str(out_dir / "merged_draft.docx")
        self.generator.merge_modules(module_outputs, merged_path, project_name)

        evidence_chains = self.evidence.build_all(
            items, mode=evidence_mode, domain=active_domain
        )

        result = {
            "task_id": task.id,
            "output_mode": output_mode,
            "evidence_mode": evidence_mode,
            "include_images": include_images,
            "domain": active_domain,
            "use_tender_template": use_tender_template,
            "project_name": project_name,
            "output_dir": str(out_dir.resolve()),
            "merged": merged_path,
            "modules": [
                {
                    "module": m.module.value,
                    "path": m.output_path,
                    "item_count": m.item_count,
                    "gap_count": m.gap_count,
                }
                for m in module_outputs
            ],
            "total_gaps": sum(m.gap_count for m in module_outputs),
            "evidence_chains": [
                {
                    "requirement": c.requirement_title,
                    "case": c.case_title,
                    "complete": c.complete,
                    "completion_rate": c.completion_rate,
                    "steps": [
                        {
                            "name": s.name,
                            "satisfied": s.satisfied,
                            "image_path": s.image_path,
                        }
                        for s in c.steps
                    ],
                }
                for c in evidence_chains
            ],
        }
        return result

    def _generate_parallel(self, **kwargs) -> List[ModuleOutput]:
        modules: List[BidModule] = kwargs.pop("modules")
        ordered = sorted(
            modules, key=lambda m: MODULE_ORDER.index(m) if m in MODULE_ORDER else 99
        )
        outputs: List[ModuleOutput] = []

        with ThreadPoolExecutor(max_workers=len(ordered)) as pool:
            futures = {
                pool.submit(
                    self.generator.generate_module,
                    module=mod,
                    items=kwargs["items"],
                    template_path=kwargs.get("template_path"),
                    tender_template_path=kwargs.get("tender_template_path"),
                    output_dir=kwargs["output_dir"],
                    output_mode=kwargs["output_mode"],
                    project_name=kwargs["project_name"],
                    use_tender_template=kwargs.get("use_tender_template", False),
                    evidence_mode=kwargs.get("evidence_mode", "reference"),
                    include_images=kwargs.get("include_images", True),
                    domain=kwargs.get("domain", "general"),
                ): mod
                for mod in ordered
            }
            for fut in as_completed(futures):
                outputs.append(fut.result())

        outputs.sort(
            key=lambda m: MODULE_ORDER.index(m.module) if m.module in MODULE_ORDER else 99
        )
        return outputs

    def _project_name(self, task: BidTask) -> str:
        name = Path(task.filename).stem
        for suffix in ("招标文件", "招标", "标书"):
            name = name.replace(suffix, "")
        return name.strip() or task.filename

    def _tender_file_path(self, task: BidTask) -> Optional[str]:
        from app.services.storage import StorageService

        storage = StorageService().local_path(task.object_key)
        if storage.exists() and storage.suffix.lower() in (".docx", ".doc"):
            return str(storage)
        return None
