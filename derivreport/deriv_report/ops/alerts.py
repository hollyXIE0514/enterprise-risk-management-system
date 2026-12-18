"""ops/alerts.py：告警判定（积压 / 租约冲突 / 卡住任务）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..config import settings
from ..store.mongo import get_db

STUCK_STATUSES = ("QUEUED", "REGENERATING", "EDIT_QUEUED")
STUCK_AFTER = timedelta(minutes=30)


def collect_alerts() -> list[str]:
    db = get_db()
    alerts: list[str] = []

    latest = db["dr_worker_metrics"].find_one(sort=[("at", -1)]) or {}
    pending = int(latest.get("pending_high", 0)) + int(latest.get("pending_normal", 0))
    if pending > settings.ALERT_PENDING_THRESHOLD:
        alerts.append(f"队列积压：{pending} 条（阈值 {settings.ALERT_PENDING_THRESHOLD}）")

    conflicts = int(latest.get("lease_conflicts", 0) or 0)
    if conflicts > settings.ALERT_LEASE_CONFLICTS_PER_MIN:
        alerts.append(f"租约冲突：{conflicts} 次（阈值 {settings.ALERT_LEASE_CONFLICTS_PER_MIN}）")

    cutoff = datetime.now(timezone.utc) - STUCK_AFTER
    stuck = list(
        db["dr_tasks"].find(
            {"status": {"$in": list(STUCK_STATUSES)}, "created_at": {"$lt": cutoff}},
            {"task_id": 1, "status": 1, "_id": 0},
        ).limit(20)
    )
    for task in stuck:
        alerts.append(f"任务疑似卡住：{task['task_id']}（{task['status']}）")

    return alerts
