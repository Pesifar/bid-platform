"""生成流程异步化：start_generation 必须立即返回且不在请求内跑重活"""

import uuid

import pytest

from app.models.entities import BidTask
from app.schemas.bid import BidModule, BidStatus
from app.services.bid_orchestrator import BidOrchestrator


def _make_task(db, status: str) -> str:
    task = BidTask(
        id=str(uuid.uuid4()),
        filename="t.docx",
        object_key="k",
        status=status,
    )
    db.add(task)
    db.commit()
    return task.id


def test_start_generation_schedules_and_returns_immediately(db_session):
    task_id = _make_task(db_session, BidStatus.CONFIRMED.value)
    orch = BidOrchestrator(db_session)

    scheduled = []

    def fake_scheduler(func, *args, **kwargs):
        scheduled.append((func, args, kwargs))

    result = orch.start_generation(
        task_id,
        modules=[BidModule.TECHNICAL],
        options={"output_mode": "hybrid"},
        scheduler=fake_scheduler,
    )

    # 立即返回 generating 状态
    assert result["status"] == BidStatus.GENERATING.value
    # 已落库为 generating
    refreshed = db_session.query(BidTask).filter(BidTask.id == task_id).first()
    assert refreshed.status == BidStatus.GENERATING.value
    # 重活被调度到后台，而不是同步执行
    assert len(scheduled) == 1
    # 尚未产出文件（后台还没跑）
    assert not refreshed.output_files


def test_start_generation_requires_confirmed(db_session):
    task_id = _make_task(db_session, BidStatus.SCORED.value)
    orch = BidOrchestrator(db_session)
    with pytest.raises(ValueError):
        orch.start_generation(
            task_id,
            modules=[BidModule.TECHNICAL],
            options={},
            scheduler=lambda *a, **k: None,
        )
