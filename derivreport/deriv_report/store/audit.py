"""store/audit.py：审计日志（谁、何时、对哪个版本、做了什么）。

写接口成功后调用 `record(...)`；`GET /api/tasks/{id}/audit-log` 查询。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from .indexes import COLLECTIONS
from .mongo import get_db


def record(
    *,
    actor: dict,
    action: str,
    task_id: str,
    version: str = "",
    target_digest: str = "",
    reason: str = "",
    ip: str = "",
) -> None:
    """写一条审计记录（失败不抛出：留痕不阻断业务）。"""
    try:
        get_db()[COLLECTIONS["audit_log"]].insert_one(
            {
                "actor": actor,
                "action": action,
                "task_id": task_id,
                "version": version,
                "target_digest": target_digest,
                "reason": reason,
                "ip": ip,
                "at": datetime.now(timezone.utc),
            }
        )
    except Exception:
        pass


def list_logs(task_id: str, limit: int = 200) -> list[dict]:
    docs = list(
        get_db()[COLLECTIONS["audit_log"]]
        .find({"task_id": task_id})
        .sort("at", 1)
        .limit(limit)
    )
    for doc in docs:
        doc.pop("_id", None)
        if isinstance(doc.get("at"), datetime):
            doc["at"] = doc["at"].isoformat()
    return docs
