"""测试用鉴权辅助：直接签发 token（不走登录/数据库）。"""

from __future__ import annotations

from api.security import Principal, create_token


def auth_header(name: str = "测试审核员", role: str = "reviewer", user_id: str = "u-test") -> dict:
    return {"Authorization": f"Bearer {create_token(Principal(user_id, name, role))}"}


DEFAULT_HEADERS = auth_header()
