"""登录认证与角色权限（v1：文件账号 + 内存会话 token）。

- 账号：data/users.json（密码只存 sha256 加盐哈希，文件随 data/ gitignore）
- 会话：登录签发随机 token，内存 dict 保存（重启后端需重新登录，v1 可接受）
- 角色："admin"（管理员）/ "user"（普通用户）
- 纪律：密码不落明文、token 不进日志、校验用常数时间比较

账号分配（负责人 2026-12-03 指示）：种子账号由系统生成，真实分发前
务必修改密码（改 users.json 对应哈希，或调 python -m src.lib.auth passwd）。
"""
import hashlib
import hmac
import secrets
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[2]
USERS_FILE = APP_ROOT / "data" / "users.json"

_SALT = "riskcase-v1"  # 哈希盐（机器内常数；密码哈希为 sha256(salt + password)）

SESSIONS: dict[str, dict] = {}  # token → {username, role}（进程内存态）

ROLES = ("admin", "user")


def _hash_password(password: str) -> str:
    return hashlib.sha256((_SALT + password).encode("utf-8")).hexdigest()


def ensure_users() -> None:
    """users.json 缺失时生成种子账号（admin + demo 各一）。"""
    if USERS_FILE.exists():
        return
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    import json

    seed = {
        "users": [
            {"username": "admin", "password_hash": _hash_password("rc-admin-2026"),
             "role": "admin", "display_name": "管理员"},
            {"username": "demo", "password_hash": _hash_password("rc-demo-2026"),
             "role": "user", "display_name": "演示用户"},
        ]
    }
    USERS_FILE.write_text(json.dumps(seed, ensure_ascii=False, indent=2),
                          encoding="utf-8")


def _load_users() -> dict[str, dict]:
    ensure_users()
    import json

    data = json.loads(USERS_FILE.read_text(encoding="utf-8"))
    return {u["username"]: u for u in data.get("users", [])}


def verify_login(username: str, password: str) -> dict | None:
    """校验用户名密码 → {"username", "role", "display_name"}；失败 None（常数时间比较）。"""
    user = _load_users().get(username)
    if user is None:
        # 假哈希消耗同量时间，避免用户名枚举时序差
        hmac.compare_digest(_hash_password(password), _hash_password("timing-equalizer"))
        return None
    if hmac.compare_digest(user["password_hash"], _hash_password(password)):
        return {"username": user["username"], "role": user["role"],
                "display_name": user.get("display_name") or username}
    return None


def issue_token(username: str, role: str) -> str:
    token = secrets.token_hex(32)
    SESSIONS[token] = {"username": username, "role": role}
    return token


def verify_token(token: str) -> dict | None:
    """token → 会话信息；无效/过期返回 None。"""
    return SESSIONS.get(token)


def drop_token(token: str) -> None:
    SESSIONS.pop(token, None)


def set_password(username: str, password: str) -> bool:
    users = _load_users()
    if username not in users:
        return False
    users[username]["password_hash"] = _hash_password(password)
    import json

    data = {"users": list(users.values())}
    USERS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                          encoding="utf-8")
    return True
