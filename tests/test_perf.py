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


import logging

import pytest


def test_record_writes_one_row_with_context(perf_db):
    import app.perf as perf

    with perf.run_scope(task_id="t-1", domain="finance"):
        perf.record(kind="stage", stage="parse", duration_ms=5)

    from app.models.entities import PerfEvent

    s = perf_db()
    rows = s.query(PerfEvent).all()
    assert len(rows) == 1
    assert rows[0].task_id == "t-1"
    assert rows[0].domain == "finance"
    assert rows[0].run_id  # 自动生成
    assert rows[0].stage == "parse"
    s.close()


def test_nested_calls_share_run_id_and_scopes_isolated(perf_db):
    import app.perf as perf
    from app.models.entities import PerfEvent

    def inner():
        perf.record(kind="stage", stage="b", duration_ms=1)

    with perf.run_scope(task_id="t-1"):
        perf.record(kind="stage", stage="a", duration_ms=1)
        inner()  # 嵌套调用应共享同一 run_id
    with perf.run_scope(task_id="t-2"):
        perf.record(kind="stage", stage="c", duration_ms=1)

    s = perf_db()
    rows = s.query(PerfEvent).order_by(PerfEvent.stage).all()
    a, b, c = rows
    assert a.run_id == b.run_id          # 同 scope 内共享
    assert a.run_id != c.run_id          # 两个独立 scope 不串
    assert a.task_id == b.task_id == "t-1"
    assert c.task_id == "t-2"
    s.close()


def test_context_resets_after_scope(perf_db):
    import app.perf as perf
    from app.models.entities import PerfEvent

    with perf.run_scope(task_id="t-1"):
        pass
    perf.record(kind="stage", stage="orphan", duration_ms=1)  # scope 外

    s = perf_db()
    row = s.query(PerfEvent).filter_by(stage="orphan").one()
    assert row.run_id is None
    assert row.task_id is None
    s.close()


def test_track_records_duration_and_propagates_exception(perf_db):
    import app.perf as perf
    from app.models.entities import PerfEvent

    with pytest.raises(ValueError):
        with perf.track(stage="boom", kind="stage"):
            raise ValueError("kaboom")

    s = perf_db()
    row = s.query(PerfEvent).filter_by(stage="boom").one()  # 异常仍写记录
    assert row.duration_ms >= 0
    s.close()


def test_record_swallows_db_errors(perf_db, monkeypatch, caplog):
    import app.perf as perf

    class _BoomSession:
        def add(self, *_):
            raise RuntimeError("db down")

        def commit(self):  # pragma: no cover
            pass

        def close(self):
            pass

    monkeypatch.setattr(perf, "_session_factory", lambda: _BoomSession())
    with caplog.at_level(logging.WARNING):
        perf.record(kind="stage", stage="x", duration_ms=1)  # 不得抛出
    assert any("perf" in r.message.lower() or r.levelno == logging.WARNING
               for r in caplog.records)


def test_perf_tracking_off_writes_nothing(perf_db, monkeypatch):
    import app.perf as perf
    from app.config import get_settings
    from app.models.entities import PerfEvent

    monkeypatch.setattr(get_settings(), "perf_tracking", False)
    perf.record(kind="stage", stage="off", duration_ms=1)

    s = perf_db()
    assert s.query(PerfEvent).count() == 0
    s.close()


def test_compute_cost_known_and_unknown_model():
    import app.perf as perf
    from decimal import Decimal

    # gpt-4o: (0.0025, 0.010)/1K → 1000*0.0025/1000 + 200*0.010/1000
    cost = perf.compute_cost("gpt-4o", 1000, 200)
    assert cost == Decimal("0.004500")
    assert perf.compute_cost("no-such-model", 1000, 200) is None
