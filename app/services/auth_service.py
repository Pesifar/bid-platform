"""简单管理员鉴权"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Optional

from app.config import get_settings

settings = get_settings()
TOKEN_TTL_SECONDS = 24 * 3600


def create_token(username: str) -> str:
    payload = {
        "u": username,
        "role": "admin",
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    data = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig = hmac.new(
        settings.auth_secret.encode(),
        data.encode(),
        hashlib.sha256,
    ).hexdigest()
    return f"{data}.{sig}"


def verify_token(token: str) -> Optional[dict]:
    if not token or "." not in token:
        return None
    data, sig = token.rsplit(".", 1)
    expected = hmac.new(
        settings.auth_secret.encode(),
        data.encode(),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    pad = "=" * (-len(data) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(data + pad))
    except (json.JSONDecodeError, ValueError):
        return None
    if payload.get("exp", 0) < time.time():
        return None
    return payload


def authenticate(username: str, password: str) -> bool:
    return (
        username == settings.admin_username
        and password == settings.admin_password
    )
