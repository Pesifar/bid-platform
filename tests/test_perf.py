"""LLM/RAG 埋点（app/perf.py）测试"""

from app.config import get_settings


def test_perf_settings_defaults():
    s = get_settings()
    assert s.perf_tracking is True
    # 价目表至少含默认 gpt-4o，且为 (输入, 输出) 二元组
    assert "gpt-4o" in s.llm_prices
    assert len(s.llm_prices["gpt-4o"]) == 2


from decimal import Decimal


def test_perf_event_model_insert(db_session):
    from app.models.entities import PerfEvent

    row = PerfEvent(
        run_id="run-1",
        task_id="task-1",
        domain="energy",
        kind="llm",
        stage="chat",
        model="gpt-4o",
        prompt_tokens=100,
        completion_tokens=20,
        total_tokens=120,
        cost_usd=Decimal("0.000450"),
        duration_ms=1234,
        meta={"token_source": "usage"},
    )
    db_session.add(row)
    db_session.commit()

    got = db_session.query(PerfEvent).one()
    assert got.id  # _uuid 自动生成
    assert got.ts is not None
    assert got.kind == "llm"
    assert got.total_tokens == 120
    assert Decimal(str(got.cost_usd)) == Decimal("0.000450")
    assert got.meta["token_source"] == "usage"
