"""管理员登录 API"""

from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel

from app.services.auth_service import authenticate, create_token, verify_token

router = APIRouter()


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    token: str
    user: dict


class UserResponse(BaseModel):
    username: str
    role: str


def get_current_user(authorization: str = Header(default="")) -> dict:
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "未登录或令牌无效")
    token = authorization[7:].strip()
    payload = verify_token(token)
    if not payload:
        raise HTTPException(401, "登录已过期，请重新登录")
    return {"username": payload["u"], "role": payload.get("role", "admin")}


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest):
    if not authenticate(body.username, body.password):
        raise HTTPException(401, "用户名或密码错误")
    token = create_token(body.username)
    return LoginResponse(
        token=token,
        user={"username": body.username, "role": "admin"},
    )


@router.get("/me", response_model=UserResponse)
def me(user: dict = Depends(get_current_user)):
    return UserResponse(username=user["username"], role=user["role"])


@router.post("/logout")
def logout():
    # 令牌为无状态签名令牌：服务端不维护会话，登出由前端清除本地令牌完成。
    # 如需服务端强制吊销（黑名单/短 TTL + 刷新令牌），属于后续安全增强项。
    return {"ok": True}
