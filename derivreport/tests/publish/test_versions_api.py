"""出新版本接口（v8-B）。"""

from __future__ import annotations

from fastapi.testclient import TestClient

import api.main as api_main
from api.main import app
from api.security import Principal, create_token
from deriv_report.store.mongo import get_db

HEADERS = {
    "Authorization": f"Bearer {create_token(Principal('u-test', '张三', 'reviewer'))}"
}
client = TestClient(app, headers=HEADERS)
TASK = "T-VERSIONS-API"


def _seed(status: str = "FINAL") -> None:
    db = get_db()
    db["dr_tasks"].delete_many({"task_id": {"$regex": f"^{TASK}"}})
    db["dr_reports"].delete_many({"task_id": TASK})
    db["dr_tasks"].insert_one(
        {
            "task_id": TASK,
            "status": status,
            "case_bundle_path": "tests/fixtures/real_based/case_bundle_v3.0.json",
            "derivative_bundle_path": "tests/fixtures/real_based/derivative_bundle_v3.0.json",
            "report_type": "HEDGE_STRATEGY_EVAL",
        }
    )


def test_new_version_from_final(monkeypatch):
    monkeypatch.setattr(api_main, "enqueue_task", lambda *a, **k: "0-1")
    _seed("FINAL")
    get_db()["dr_reports"].insert_one(
        {"task_id": TASK, "report_version": "1.0.0", "published": True}
    )
    resp = client.post(f"/api/tasks/{TASK}/versions")
    assert resp.status_code == 200
    body = resp.json()
    assert body["report_version"] == "1.1.0"
    assert body["task_id"] == f"{TASK}-v1.1.0"

    child = get_db()["dr_tasks"].find_one({"task_id": body["task_id"]})
    assert child["parent_task_id"] == TASK
    assert child["status"] == "QUEUED"


def test_new_version_requires_final(monkeypatch):
    monkeypatch.setattr(api_main, "enqueue_task", lambda *a, **k: "0-1")
    _seed("REPORT_READY")
    resp = client.post(f"/api/tasks/{TASK}/versions")
    assert resp.status_code == 409


def test_new_version_unknown_task():
    resp = client.post("/api/tasks/T-NOPE/versions")
    assert resp.status_code == 404
