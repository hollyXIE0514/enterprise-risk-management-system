"""配额、优先级与告警（v8-G）。"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.security import Principal, create_token
from deriv_report.ops.alerts import collect_alerts
from deriv_report.store.mongo import get_db
from deriv_report.store.quotas import check_task_quota, get_quota, used_today
from worker.main import HIGH_STREAM_TMPL, enqueue_task

HEADERS = {
    "Authorization": f"Bearer {create_token(Principal('u-quota', '张三', 'reviewer'))}"
}
client = TestClient(app, headers=HEADERS)
TENANT = "u-quota"


def _clean():
    db = get_db()
    db["dr_quotas"].delete_many({"tenant": TENANT})
    db["dr_tasks"].delete_many({"tenant": TENANT})
    db["dr_tasks"].delete_many({"task_id": {"$in": ["T-STUCK", "T-Q1", "T-Q2", "T-Q3"]}})
    db["dr_worker_metrics"].delete_many({})


def test_default_quota_is_permissive():
    _clean()
    quota = get_quota(TENANT)
    assert quota["tasks_per_day"] > 0
    allowed, info = check_task_quota(TENANT)
    assert allowed and info["used"] == 0


def test_quota_limit_enforced():
    _clean()
    get_db()["dr_quotas"].insert_one({"tenant": TENANT, "tasks_per_day": 1})
    assert used_today(TENANT) == 0
    get_db()["dr_tasks"].insert_one(
        {"task_id": "T-Q1", "tenant": TENANT, "created_at": datetime.now(timezone.utc)}
    )
    allowed, info = check_task_quota(TENANT)
    assert used_today(TENANT) == 1
    assert allowed is False
    assert info["limit"] == 1


def test_submit_returns_429_when_quota_exhausted():
    _clean()
    get_db()["dr_quotas"].insert_one({"tenant": TENANT, "tasks_per_day": 1})
    get_db()["dr_tasks"].insert_one(
        {"task_id": "T-Q2", "tenant": TENANT, "created_at": datetime.now(timezone.utc)}
    )
    resp = client.post(
        "/api/tasks",
        json={
            "task_id": "T-Q3",
            "case_bundle_path": "a.json",
            "derivative_bundle_path": "b.json",
        },
    )
    assert resp.status_code == 429
    assert "配额" in str(resp.json()["detail"])


def test_high_priority_goes_to_high_stream():
    from deriv_report.store.redis import get_stream_client

    r = get_stream_client()
    high = HIGH_STREAM_TMPL.format(mode="live")
    r.xtrim(high, maxlen=0, approximate=False)
    enqueue_task(
        {"task_id": "T-PRIO", "case_bundle_path": "a", "derivative_bundle_path": "b"},
        priority="high",
    )
    assert r.xlen(high) == 1
    r.xtrim(high, maxlen=0, approximate=False)


def test_alerts_detect_backlog_and_stuck():
    _clean()
    get_db()["dr_worker_metrics"].insert_one(
        {"pending_high": 80, "pending_normal": 80, "lease_conflicts": 99}
    )
    old = datetime.now(timezone.utc).replace(year=2020)
    get_db()["dr_tasks"].insert_one(
        {"task_id": "T-STUCK", "status": "QUEUED", "created_at": old}
    )
    alerts = collect_alerts()
    text = " ".join(alerts)
    assert "队列积压" in text
    assert "租约冲突" in text
    assert "任务疑似卡住" in text
