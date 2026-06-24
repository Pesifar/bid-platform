"""投标文件生成任务（同步为主，Celery 可选）"""

from __future__ import annotations

from typing import Any, Dict, List

from app.config import get_settings

settings = get_settings()

try:
    from celery import Celery

    celery_app = Celery(
        "bid_platform",
        broker=settings.celery_broker_url,
        backend=settings.celery_result_backend,
    )
    CELERY_AVAILABLE = True
except Exception:
    celery_app = None
    CELERY_AVAILABLE = False


def _run_generation(task_id: str, modules: List[str], options: Dict[str, Any]) -> dict:
    from app.db import SessionLocal
    from app.models.entities import BidTask
    from app.schemas.bid import BidModule
    from app.services.bid_generation_service import BidGenerationService
    from app.services.bid_orchestrator import BidOrchestrator

    db = SessionLocal()
    try:
        task = db.query(BidTask).filter(BidTask.id == task_id).first()
        if not task:
            raise ValueError("任务不存在")

        service = BidGenerationService(db)
        result = service.generate(
            task,
            modules=[BidModule(m) for m in modules],
            output_mode=options.get("output_mode", "hybrid"),
            evidence_mode=options.get("evidence_mode", "reference"),
            include_images=options.get("include_images", True),
            use_tender_template=options.get("use_tender_template", False),
            use_standard_template=options.get("use_standard_template", False),
            domain=options.get("domain"),
        )
        orchestrator = BidOrchestrator(db)
        orchestrator.finalize_generation(task_id, result)
        result["mode"] = "sync"
        result["status"] = "draft_ready"
        return result
    finally:
        db.close()


def generate_modules_sync(
    task_id: str,
    modules: List[str],
    output_mode: str = "hybrid",
    **options: Any,
) -> dict:
    opts = {"output_mode": output_mode, **options}
    return _run_generation(task_id, modules, opts)


def generate_modules_async(
    task_id: str,
    modules: List[str],
    output_mode: str = "hybrid",
    **options: Any,
) -> dict:
    return generate_modules_sync(task_id, modules, output_mode, **options)


def run_generation_job(task_id: str, modules: List[str], options: Dict[str, Any]) -> None:
    """后台生成作业：失败时把任务状态置为 failed，避免卡在 generating。"""
    try:
        _run_generation(task_id, modules, options)
    except Exception as exc:  # noqa: BLE001 后台作业需兜住所有异常
        import logging

        from app.db import SessionLocal
        from app.models.entities import BidTask
        from app.schemas.bid import BidStatus

        logging.getLogger(__name__).exception("生成任务失败: %s", task_id)
        db = SessionLocal()
        try:
            task = db.query(BidTask).filter(BidTask.id == task_id).first()
            if task:
                task.status = BidStatus.FAILED.value
                task.confirm_comment = f"生成失败：{exc}"[:500]
                db.commit()
        finally:
            db.close()
