"""LLM/RAG 埋点（app/perf.py）测试"""

from app.config import get_settings


def test_perf_settings_defaults():
    s = get_settings()
    assert s.perf_tracking is True
    # 价目表至少含默认 gpt-4o，且为 (输入, 输出) 二元组
    assert "gpt-4o" in s.llm_prices
    assert len(s.llm_prices["gpt-4o"]) == 2
