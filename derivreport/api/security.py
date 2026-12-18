"""api/security.py：身份与授权（JWT + 角色）。

设计要点（v8-A）：
- 写接口一律要求 Bearer token；`reviewer` 等身份字段**只从 token 取**，请求体不可覆盖；
- 角色：reviewer（提交/编辑/审批/撤销）、auditor（只读核查与交接包）、admin（全部）；
- token 自包含（HS256），登录只用于换取 token；用户存 `dr_users`（bcrypt 哈希）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

from fastapi import Depends, Header, HTTPException
from jose import JWTError, jwt

from deriv_report.config import settings

ALGORITHM = "HS256"


@dataclass(frozen=True)
class Principal:
    user_id: str
    name: str
    role: str

    def as_dict(self) -> dict:
        return {"user_id": self.user_id, "name": self.name, "role": self.role}


def create_token(principal: Principal, ttl_hours: int | None = None) -> str:
    ttl = ttl_hours if ttl_hours is not None else settings.JWT_TTL_HOURS
    payload = {
        "sub": principal.user_id,
        "name": principal.name,
        "role": principal.role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=ttl),
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=ALGORITHM)


def decode_token(token: str) -> Principal:
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[ALGORITHM])
    except JWTError as exc:
        raise HTTPException(status_code=401, detail=f"凭证无效：{exc}") from exc
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="凭证缺少用户标识")
    return Principal(user_id=str(user_id), name=str(payload.get("name") or ""), role=str(payload.get("role") or "viewer"))


def current_principal(authorization: str | None = Header(default=None)) -> Principal:
    """FastAPI 依赖：从 Authorization: Bearer <token> 解析身份。"""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="缺少 Bearer token")
    return decode_token(authorization.split(" ", 1)[1].strip())


def require_role(*roles: str):
    """角色依赖工厂：require_role("reviewer", "admin")。"""
    allowed: Iterable[str] = roles or ("admin",)

    def _check(principal: Principal = Depends(current_principal)) -> Principal:
        if principal.role not in allowed and principal.role != "admin":
            raise HTTPException(status_code=403, detail=f"角色 {principal.role} 无权执行该操作")
        return principal

    return _check
