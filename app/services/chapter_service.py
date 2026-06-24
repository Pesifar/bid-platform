"""单章节生成：定点补写某一节（对标喜鹊 /chapter）"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.schemas.bid import BidModule, ScoringItem
from app.services.bid_generation_service import BidGenerationService
from app.services.content_resolver import ContentResolver
from app.services.word_generator import WordGenerator


class ChapterService:
    def __init__(self, db: Session):
        self.db = db
        self.generator = BidGenerationService(db)
        self.word_gen = WordGenerator(ContentResolver(db))

    def generate_chapter(
        self,
        task_id: str,
        requirement_id: str,
        *,
        output_mode: str = "hybrid",
        custom_instruction: str = "",
    ) -> dict:
        from app.models.entities import BidTask
        from app.schemas.bid import ScoringResult

        task = self.db.query(BidTask).filter(BidTask.id == task_id).first()
        if not task or not task.scoring_result:
            raise ValueError("请先完成评分")

        scoring = ScoringResult(**task.scoring_result)
        target: Optional[ScoringItem] = None
        for item in scoring.items:
            if item.requirement.id == requirement_id:
                target = item
                break
        if not target:
            raise ValueError(f"未找到评分项: {requirement_id}")

        if custom_instruction:
            target = target.model_copy(
                update={
                    "requirement": target.requirement.model_copy(
                        update={"description": f"{target.requirement.description}\n{custom_instruction}"}
                    )
                }
            )

        module = (
            BidModule.BUSINESS
            if target.requirement.section in {"商务", "资格", "资质", "案例"}
            else BidModule.TECHNICAL
        )

        out_dir = self.generator.output_dir(task_id)
        chapter_dir = out_dir / "chapters"
        chapter_dir.mkdir(parents=True, exist_ok=True)

        output = self.word_gen.generate_module(
            module=module,
            items=[target],
            template_path=None,
            tender_template_path=None,
            output_dir=str(chapter_dir),
            output_mode=output_mode,
            project_name=self.generator._project_name(task),
            domain=task.domain or "general",
        )

        chapter_path = Path(output.output_path)
        final_path = chapter_dir / f"chapter_{requirement_id}.docx"
        if chapter_path.exists():
            chapter_path.rename(final_path)

        return {
            "task_id": task_id,
            "requirement_id": requirement_id,
            "title": target.requirement.title,
            "module": module.value,
            "path": str(final_path.resolve()),
            "satisfied": output.sections[0].satisfied if output.sections else False,
            "custom_instruction": custom_instruction,
        }
