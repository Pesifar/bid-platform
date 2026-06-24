"""鉴权令牌：签发/校验/过期/篡改（关键安全路径特性测试）"""

import time

from app.services import auth_service
from app.services.auth_service import authenticate, create_token, verify_token


def test_roundtrip_token_is_valid():
    token = create_token("admin")
    payload = verify_token(token)
    assert payload is not None
    assert payload["u"] == "admin"
    assert payload["role"] == "admin"


def test_tampered_signature_rejected():
    token = create_token("admin")
    data, _sig = token.rsplit(".", 1)
    forged = f"{data}.deadbeef"
    assert verify_token(forged) is None


def test_tampered_payload_rejected():
    token = create_token("admin")
    _data, sig = token.rsplit(".", 1)
    # 换一个 payload 但沿用原签名 → 必须被拒
    other = create_token("attacker").rsplit(".", 1)[0]
    assert verify_token(f"{other}.{sig}") is None


def test_expired_token_rejected(monkeypatch):
    monkeypatch.setattr(auth_service, "TOKEN_TTL_SECONDS", -1)
    token = create_token("admin")
    assert verify_token(token) is None


def test_garbage_token_rejected():
    assert verify_token("") is None
    assert verify_token("not-a-token") is None


def test_authenticate_matches_configured_admin():
    s = auth_service.settings
    assert authenticate(s.admin_username, s.admin_password) is True
    assert authenticate(s.admin_username, "wrong") is False
    assert authenticate("nobody", s.admin_password) is False
