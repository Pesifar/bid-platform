from app.config import get_settings


def test_ocr_settings_defaults():
    s = get_settings()
    assert s.ocr_enabled is True
    assert s.ocr_service_url == "http://localhost:8001"
    assert s.ocr_timeout == 120
    assert s.ocr_scanned_char_threshold == 20
    # 缓存目录默认挂在 data_dir 下
    assert s.ocr_cache_dir.endswith("ocr_cache")
