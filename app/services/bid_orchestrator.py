"""标书主流程编排：读 → 评 → 确认 → 生成（P2）"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import List, Optional

from sqlalchemy.orm import Session

from app.config import get_settings
from app.knowledge.parser import DocumentParser
from app.models.entities import BidTask
from app.schemas.bid import (
    BidModule,
    BidStatus,
    BidTaskResponse,
    ScoringItem,
    ScoringResult,
    TenderParseResult,
)
from app.services.bid_generation_service import BidGenerationService
from app.services.business_checklist_service import BusinessChecklistService
from app.services.chapter_service import ChapterService
from app.services.document_fetcher import DocumentFetcher
from app.services.domain_detector import DomainDetector
from app.services.bid_evaluation_service import BidEvaluationService
from app.services.duplicate_check_service import DuplicateCheckService
from app.services.evidence_chain import EvidenceChainService
from app.services.historical_bid_writer import HistoricalBidWriter
from app.services.tender_diff_service import TenderDiffService
from app.services.outline_service import OutlineService
from app.services.risk_review_service import RiskReviewService
from app.services.scoring_service import ScoringService
from app.services.tender_reader import TenderReader


def safe_chapter_path(data_dir: str, task_id: str, req_id: str) -> Path:
    """解析章节 docx 路径，限制在 ``<data_dir>/outputs/<task_id>/chapters`` 内。

    ``req_id`` 来自下载接口的 ``file`` 查询参数，必须防止 ``../`` 路径穿越。
    """
    chapters_dir = (Path(data_dir) / "outputs" / task_id / "chapters").resolve()
    candidate = (chapters_dir / f"chapter_{req_id}.docx").resolve()
    if candidate.parent != chapters_dir:
        raise ValueError(f"非法的章节标识: {req_id}")
    return candidate


class BidOrchestrator:
    def __init__(self, db: Session):
        self.db = db
        self.reader = TenderReader()
        self.scorer = ScoringService(db)
        self.generator = BidGenerationService(db)
        self.fetcher = DocumentFetcher()
        self.domain_detector = DomainDetector()

    def create_task(self, filename: str, object_key: str) -> BidTaskResponse:
        task = BidTask(
            id=str(uuid.uuid4()),
            filename=filename,
            object_key=object_key,
            status=BidStatus.UPLOADED.value,
        )
        self.db.add(task)
        self.db.commit()
        self.db.refresh(task)
        return self._to_response(task)

    def create_task_from_path(self, file_path: str) -> BidTaskResponse:
        path = Path(file_path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"文件不存在: {path}")

        object_key = self.fetcher.save_path(path)
        return self.create_task(filename=path.name, object_key=object_key)

    def get_task(self, task_id: str) -> Optional[BidTaskResponse]:
        task = self.db.query(BidTask).filter(BidTask.id == task_id).first()
        return self._to_response(task) if task else None

    def get_parse_result(self, task_id: str) -> TenderParseResult:
        task = self._get(task_id)
        if not task.parse_result:
            raise ValueError("请先完成招标文件解析")
        return TenderParseResult(**task.parse_result)

    def detect_domain(self, task_id: str) -> dict:
        task = self._get(task_id)
        if task.parse_result:
            text = "\n".join(
                r.get("description", "") + r.get("title", "")
                for r in task.parse_result.get("requirements", [])
            )
        else:
            file_bytes = self.fetcher.download(task.object_key)
            text = DocumentParser().parse_bytes(file_bytes, task.filename).full_text
        return self.domain_detector.detect(text)

    def parse_tender(self, task_id: str, auto_detect_domain: bool = False) -> dict:
        task = self._get(task_id)
        file_bytes = self.fetcher.download(task.object_key)
        parse_result = self.reader.read(file_bytes, task.filename)
        # full_text 仅用于领域识别等瞬时用途，不持久化（避免 parse_result JSON 膨胀）
        full_text = parse_result.pop("full_text", "")
        task.parse_result = parse_result
        task.status = BidStatus.PARSED.value
        if auto_detect_domain:
            req_text = "\n".join(
                r.get("description", "") for r in parse_result.get("requirements", [])
            )
            detected = self.domain_detector.detect(req_text or full_text)
            task.domain = detected["domain"]
            parse_result["detected_domain"] = detected
        self.db.commit()
        return parse_result

    def score_tender(
        self,
        task_id: str,
        domain: str = "general",
        partial_credit: bool = True,
        use_history_match: bool = False,
    ) -> dict:
        task = self._get(task_id)
        if not task.parse_result:
            self.parse_tender(task_id)
            task = self._get(task_id)
        result = self.scorer.score(
            task,
            domain=domain,
            partial_credit=partial_credit,
            use_history_match=use_history_match,
        )
        return result.model_dump()

    def parse_and_score(
        self,
        task_id: str,
        domain: str = "general",
        partial_credit: bool = True,
        use_history_match: bool = False,
    ) -> dict:
        self.parse_tender(task_id)
        scoring = self.score_tender(
            task_id,
            domain=domain,
            partial_credit=partial_credit,
            use_history_match=use_history_match,
        )
        summary = self.scorer.get_summary(task_id)
        return {
            "parse": self.get_parse_result(task_id).model_dump(),
            "scoring": scoring,
            "summary": summary.model_dump(),
        }

    def confirm_score(
        self, task_id: str, approved: bool = True, comment: str = ""
    ) -> dict:
        task = self._get(task_id)
        if task.status != BidStatus.SCORED.value:
            raise ValueError("请先完成评分")
        if not approved:
            task.confirm_comment = comment or "人工否决，不投标"
            self.db.commit()
            return {
                "task_id": task_id,
                "status": task.status,
                "approved": False,
                "message": task.confirm_comment,
            }
        task.status = BidStatus.CONFIRMED.value
        task.confirm_comment = comment or "人工确认，进入标书编制"
        self.db.commit()
        return {
            "task_id": task_id,
            "status": task.status,
            "approved": True,
            "message": task.confirm_comment,
        }

    def generate_bid(
        self,
        task_id: str,
        modules: List[BidModule],
        output_mode: str = "hybrid",
        evidence_mode: str = "reference",
        include_images: bool = True,
        use_tender_template: bool = False,
        use_standard_template: bool = False,
        domain: Optional[str] = None,
    ) -> dict:
        task = self._get(task_id)
        if task.status not in {BidStatus.CONFIRMED.value, BidStatus.DRAFT_READY.value}:
            raise ValueError("请先人工确认评分结果")

        task.status = BidStatus.GENERATING.value
        self.db.commit()

        from app.tasks.generate_tasks import generate_modules_sync

        return generate_modules_sync(
            task_id,
            [m.value for m in modules],
            output_mode=output_mode,
            evidence_mode=evidence_mode,
            include_images=include_images,
            use_tender_template=use_tender_template,
            use_standard_template=use_standard_template,
            domain=domain or task.domain,
        )

    def start_generation(
        self,
        task_id: str,
        modules: List[BidModule],
        options: dict,
        scheduler,
        domain: Optional[str] = None,
    ) -> dict:
        """校验状态并把生成作业交给后台调度器，立即返回 generating。

        ``scheduler`` 通常是 FastAPI ``BackgroundTasks.add_task``；
        测试中可传入一个捕获调用的假实现。
        """
        task = self._get(task_id)
        if task.status not in {BidStatus.CONFIRMED.value, BidStatus.DRAFT_READY.value}:
            raise ValueError("请先人工确认评分结果")

        task.status = BidStatus.GENERATING.value
        self.db.commit()

        from app.tasks.generate_tasks import run_generation_job

        job_options = {**options, "domain": domain or options.get("domain") or task.domain}
        scheduler(run_generation_job, task_id, [m.value for m in modules], job_options)

        return {
            "task_id": task_id,
            "status": BidStatus.GENERATING.value,
            "output_mode": options.get("output_mode", "hybrid"),
            "evidence_mode": options.get("evidence_mode", "reference"),
            "domain": job_options["domain"],
            "modules": [],
        }

    def get_output(self, task_id: str) -> dict:
        task = self._get(task_id)
        if not task.output_files:
            raise ValueError("投标文件尚未生成")
        return {
            "task_id": task_id,
            "status": task.status,
            **task.output_files,
        }

    def list_tasks(
        self, limit: int = 20, status: Optional[str] = None, q: Optional[str] = None
    ) -> list[BidTaskResponse]:
        query = self.db.query(BidTask).order_by(BidTask.created_at.desc())
        if status:
            query = query.filter(BidTask.status == status)
        if q:
            query = query.filter(BidTask.filename.ilike(f"%{q}%"))
        tasks = query.limit(limit).all()
        return [self._to_response(t) for t in tasks]

    def resolve_download_path(self, task_id: str, file_key: str = "merged") -> Path:
        if file_key.startswith("chapter_"):
            req_id = file_key[len("chapter_") :]
            path = safe_chapter_path(get_settings().data_dir, task_id, req_id)
            if path.exists():
                return path
            raise FileNotFoundError(f"章节文件不存在: {req_id}")

        task = self._get(task_id)
        if not task.output_files:
            raise ValueError("投标文件尚未生成")

        # 优先按 <data_dir>/outputs/<task_id>/<key>_draft.docx 重建路径。
        # DB 里历史记录可能存了项目迁移前的绝对路径（如旧的 标书/bid-platform/…），
        # 这类绝对路径会随项目移动而失效，因此不能直接信任。
        outputs_dir = (Path(get_settings().data_dir) / "outputs" / task_id).resolve()
        rebuilt = (outputs_dir / f"{file_key}_draft.docx").resolve()
        if rebuilt.parent == outputs_dir and rebuilt.exists():
            return rebuilt

        # 回退到 DB 中记录的路径（兼容自定义输出目录等场景）
        if file_key == "merged":
            stored = task.output_files.get("merged")
            if stored and Path(stored).exists():
                return Path(stored)

        for mod in task.output_files.get("modules", []):
            if mod.get("module") == file_key or mod.get("path", "").endswith(
                f"{file_key}_draft.docx"
            ):
                stored = mod.get("path", "")
                if stored and Path(stored).exists():
                    return Path(stored)

        raise FileNotFoundError(f"找不到输出文件: {file_key}")

    def generate_outline(self, task_id: str) -> dict:
        task = self._get(task_id)
        if not task.parse_result:
            raise ValueError("请先完成招标文件解析")
        scoring_items = None
        if task.scoring_result:
            scoring_items = ScoringResult(**task.scoring_result).items
        outline = OutlineService().generate(
            requirements=task.parse_result.get("requirements", []),
            scoring_items=scoring_items,
            template_structure=task.parse_result.get("template_structure", []),
        )
        return {"task_id": task_id, **outline}

    def risk_review(self, task_id: str) -> dict:
        task = self._get(task_id)
        if not task.scoring_result:
            raise ValueError("请先完成评分预评估")
        scoring = ScoringResult(**task.scoring_result)
        outline = None
        if task.parse_result:
            outline = OutlineService().generate(
                requirements=task.parse_result.get("requirements", []),
                scoring_items=scoring.items,
            )
        review = RiskReviewService().review(
            scoring_items=scoring.items,
            total_score=scoring.total_score,
            max_score=scoring.max_score,
            pass_threshold=scoring.pass_threshold,
            outline=outline,
        )
        return {"task_id": task_id, **review}

    def business_checklist(self, task_id: str) -> dict:
        task = self._get(task_id)
        if not task.parse_result:
            raise ValueError("请先完成招标文件解析")
        scoring_items = []
        if task.scoring_result:
            scoring_items = task.scoring_result.get("items", [])
        checklist = BusinessChecklistService().build(
            requirements=task.parse_result.get("requirements", []),
            scoring_items=scoring_items,
        )
        return {"task_id": task_id, **checklist}

    def generate_chapter(
        self,
        task_id: str,
        requirement_id: str,
        output_mode: str = "hybrid",
        custom_instruction: str = "",
    ) -> dict:
        return ChapterService(self.db).generate_chapter(
            task_id,
            requirement_id,
            output_mode=output_mode,
            custom_instruction=custom_instruction,
        )

    def list_historical_packages(self, task_id: str, limit: int = 5) -> dict:
        task = self._get(task_id)
        domain = task.domain or "general"
        packages = HistoricalBidWriter(self.db).find_similar_packages(
            domain=domain, limit=limit
        )
        return {"task_id": task_id, "domain": domain, "packages": packages}

    def bid_evaluation(self, task_id: str) -> dict:
        task = self._get(task_id)
        if not task.scoring_result:
            raise ValueError("请先完成评分预评估")
        scoring = ScoringResult(**task.scoring_result)
        parse = None
        if task.parse_result:
            parse = TenderParseResult(**task.parse_result)
        return BidEvaluationService().build(task_id, scoring, parse)

    def duplicate_check(self, task_id: str) -> dict:
        task = self._get(task_id)
        if not task.scoring_result:
            raise ValueError("请先完成评分预评估")
        scoring = ScoringResult(**task.scoring_result)
        domain = task.domain or "general"
        return DuplicateCheckService(self.db).check(task_id, scoring.items, domain)

    def evidence_chains(self, task_id: str, mode: str = "reference") -> dict:
        task = self._get(task_id)
        if not task.scoring_result:
            raise ValueError("请先完成评分预评估")
        scoring = ScoringResult(**task.scoring_result)
        service = EvidenceChainService(self.db)
        chains = service.build_all(
            scoring.items, mode=mode, domain=task.domain or "general"
        )
        serialized = []
        for c in chains:
            serialized.append(
                {
                    "requirement_title": c.requirement_title,
                    "case_title": c.case_title,
                    "case_file": c.case_file,
                    "mode": c.mode,
                    "complete": c.complete,
                    "completion_rate": c.completion_rate,
                    "steps": [
                        {
                            "step_id": s.step_id,
                            "name": s.name,
                            "satisfied": s.satisfied,
                            "source_text": s.source_text,
                            "image_path": s.image_path,
                            "file_path": s.file_path,
                            "gap_reason": s.gap_reason,
                        }
                        for s in c.steps
                    ],
                }
            )
        complete = sum(1 for c in chains if c.complete)
        return {
            "task_id": task_id,
            "chains": serialized,
            "complete_count": complete,
            "total_count": len(serialized),
        }

    def tender_diff(self, task_id: str) -> dict:
        task = self._get(task_id)
        if not task.parse_result:
            raise ValueError("请先完成招标文件解析")
        return TenderDiffService(self.db).compare(
            task_id,
            task.parse_result.get("requirements", []),
            domain=task.domain or "general",
        )

    def comprehensive_review(self, task_id: str) -> dict:
        task = self._get(task_id)
        risk = self.risk_review(task_id)
        checklist = self.business_checklist(task_id)
        template_slots = []
        coverage_rate = 0.0
        if task.parse_result:
            slots = task.parse_result.get("template_structure", [])
            if slots:
                satisfied_titles = set()
                if task.scoring_result:
                    for item in task.scoring_result.get("items", []):
                        if item.get("satisfied"):
                            satisfied_titles.add(
                                item.get("requirement", {}).get("title", "")
                            )
                for slot in slots:
                    covered = any(slot in t or t in slot for t in satisfied_titles)
                    template_slots.append({"slot": slot, "covered": covered})
                coverage_rate = (
                    sum(1 for s in template_slots if s["covered"]) / len(template_slots)
                )

        checklist_rate = checklist.get("summary", {}).get("completion_rate", 0.0)
        passed = (
            risk.get("passed", False)
            and checklist_rate >= 0.6
            and risk.get("high_risk_count", 0) == 0
        )
        mandatory_gaps = 0
        if task.scoring_result:
            mandatory_gaps = task.scoring_result.get("mandatory_gap_count", 0)

        return {
            "task_id": task_id,
            "passed": passed,
            "risk_level": risk.get("risk_level", "medium"),
            "checklist_completion_rate": checklist_rate,
            "template_coverage_rate": round(coverage_rate, 3),
            "mandatory_gap_count": mandatory_gaps,
            "risk": risk,
            "checklist": checklist,
            "template_slots": template_slots,
            "recommendation": (
                "审查通过，可进入生成环节"
                if passed
                else "存在风险项或资料缺口，请补齐后再生成"
            ),
        }

    def finalize_generation(self, task_id: str, output_files: dict):
        task = self._get(task_id)
        task.output_files = output_files
        task.status = BidStatus.DRAFT_READY.value
        self.db.commit()

    def _get(self, task_id: str) -> BidTask:
        task = self.db.query(BidTask).filter(BidTask.id == task_id).first()
        if not task:
            raise ValueError("任务不存在")
        return task

    def _to_response(self, task: BidTask) -> BidTaskResponse:
        recommend = None
        parse_mode = None
        has_output = bool(task.output_files)
        if task.scoring_result:
            recommend = task.scoring_result.get("recommend_bid")
        if task.parse_result:
            parse_mode = task.parse_result.get("parse_mode")
        return BidTaskResponse(
            id=task.id,
            filename=task.filename,
            status=BidStatus(task.status),
            total_score=task.total_score,
            domain=task.domain,
            parse_mode=parse_mode,
            recommend_bid=recommend,
            has_output=has_output,
            created_at=task.created_at,
            updated_at=task.updated_at,
        )
