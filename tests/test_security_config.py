"""生产模式下不允许使用默认弱口令 / 默认签名密钥"""

import pytest

from app.config import Settings, check_production_security


def _settings(**over) -> Settings:
    base = dict(
        debug=False,
        auth_secret="a-strong-unique-secret",
        admin_password="a-strong-password",
    )
    base.update(over)
    return Settings(**base)


def test_debug_mode_allows_defaults():
    # 开发模式（debug=True）不强制
    check_production_security(_settings(debug=True, auth_secret="bid-platform-dev-secret-change-me"))


def test_production_rejects_default_secret():
    with pytest.raises(ValueError):
        check_production_security(_settings(auth_secret="bid-platform-dev-secret-change-me"))


def test_production_rejects_default_password():
    with pytest.raises(ValueError):
        check_production_security(_settings(admin_password="admin123"))


def test_production_passes_with_strong_values():
    check_production_security(_settings())
