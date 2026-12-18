"""运行模式：standalone 不依赖外部数据，connected 允许接上游和联网行情。"""

from __future__ import annotations

import json
import os
import sqlite3

MODES = ("standalone", "connected")
_override: str | None = None


def _normalize(value: str | None) -> str:
    text = (value or "").strip().lower()
    return text if text in MODES else "standalone"


def current() -> str:
    if _override in MODES:
        return _override
    return _normalize(os.environ.get("HAA_MODE"))


def is_standalone() -> bool:
    return current() == "standalone"


def label(value: str | None = None) -> str:
    return "独立运行" if (value or current()) == "standalone" else "联网运行"


def set_override(value: str) -> None:
    global _override
    value = _normalize(value)
    _override = value


def clear_override() -> None:
    global _override
    _override = None


def apply_db_setting(conn: sqlite3.Connection) -> str | None:
    """启动时读取数据库里保存的模式；没有就用环境变量。"""
    row = conn.execute("SELECT value FROM app_meta WHERE key = 'runtime_mode'").fetchone()
    if row is None:
        return None
    try:
        value = json.loads(row["value"])
    except Exception:
        value = row["value"]
    if value in MODES:
        set_override(value)
        return value
    return None


def set_mode(conn: sqlite3.Connection, value: str, user: dict) -> dict:
    from . import audit

    if user.get("role") != "admin":
        raise PermissionError("只有管理员可以切换运行模式")
    if value not in MODES:
        raise ValueError("运行模式只能是 standalone 或 connected")
    conn.execute(
        "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('runtime_mode', ?)",
        (json.dumps(value, ensure_ascii=False),),
    )
    audit.append(conn, user["name"], "切换运行模式", "system", "MODE", label(value))
    conn.commit()
    set_override(value)
    return {"mode": value, "label": label(value)}
