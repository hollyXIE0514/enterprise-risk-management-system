"""store/quotas.py：租户日配额（v8-G）。

按 `tenant`（默认取登录用户）统计当日任务数；超限返回 429。
配额可存 `dr_quotas`：{tenant, tasks_per_day}；未配置时用 settings 默认值。
"""

from __future__ import annotations

from datetime import datetime, timezone

from ..config import settings
from .indexes import COLLECTIONS
from .mongo import get_db


def _day_start() -> datetime:
    now = datetime.now(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def get_quota(tenant: str) -> dict:
    doc = get_db()[COLLECTIONS["quotas"]].find_one({"tenant": tenant}, {"_id": 0}) or {}
    return {
        "tasks_per_day": int(doc.get("tasks_per_day", settings.DEFAULT_TASKS_PER_DAY)),
        "tokens_per_day": int(doc.get("tokens_per_day", settings.DEFAULT_TOKENS_PER_DAY)),
    }


def used_today(tenant: str) -> int:
    return get_db()[COLLECTIONS["tasks"]].count_documents(
        {"tenant": tenant, "created_at": {"$gte": _day_start()}}
    )


def check_task_quota(tenant: str) -> tuple[bool, dict]:
    """返回 (allowed, info)。配额为 0 表示不限。"""
    quota = get_quota(tenant)
    limit = quota["tasks_per_day"]
    used = used_today(tenant)
    allowed = not limit or used < limit
    return allowed, {"tenant": tenant, "used": used, "limit": limit, "period": "day"}
