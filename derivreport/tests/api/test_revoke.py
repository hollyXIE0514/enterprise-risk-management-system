"""P6：签批后 24 小时内撤销。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from api.main import app
from deriv_report.store.mongo import get_db

from _auth import DEFAULT_HEADERS

client = TestClient(app, headers=DEFAULT_HEADERS)
TASK = "TASK-REVOKE"


@pytest.fixture
def seed():
    db = get_db()

    def _make(status: str, signed_hours_ago: float):
        db["dr_tasks"].delete_many({"task_id": TASK})
        db["dr_reviews"].delete_many({"task_id": TASK})
        signed_at = datetime.now(timezone.utc) - timedelta(hours=signed_hours_ago)
        db["dr_tasks"].insert_one(
            {
                "task_id": TASK,
                "status": status,
                "signed_at": signed_at.isoformat(),
                "report_hash": "deadbeef" * 8,
                "output_paths": {"pdf": "x.pdf"},
            }
        )

    yield _make
    db["dr_tasks"].delete_many({"task_id": TASK})
    db["dr_reviews"].delete_many({"task_id": TASK})


def test_revoke_within_24h(seed):
    seed("FINAL", 1)
    resp = client.post(f"/api/tasks/{TASK}/revoke?reason=口径错误&reviewer=李四")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "REVOKED"

    doc = get_db()["dr_tasks"].find_one({"task_id": TASK})
    assert doc["status"] == "REVOKED"
    assert doc["revoke_reason"] == "口径错误"
    assert doc["revoked_report_hash"] == "deadbeef" * 8

    reviews = list(get_db()["dr_reviews"].find({"task_id": TASK}))
    assert reviews and reviews[0]["decision"] == "revoke"


def test_revoke_after_24h_rejected(seed):
    seed("FINAL", 25)
    resp = client.post(f"/api/tasks/{TASK}/revoke?reason=太晚&reviewer=李四")
    assert resp.status_code == 409
    assert "24" in resp.json()["detail"]
    assert get_db()["dr_tasks"].find_one({"task_id": TASK})["status"] == "FINAL"


def test_revoke_requires_final_status(seed):
    seed("REPORT_READY", 1)
    resp = client.post(f"/api/tasks/{TASK}/revoke?reason=误操作")
    assert resp.status_code == 409


def test_revoke_missing_task():
    resp = client.post("/api/tasks/TASK-NOT-EXIST/revoke?reason=x")
    assert resp.status_code == 404
