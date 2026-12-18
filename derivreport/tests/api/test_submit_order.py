"""提交顺序：必须先落 QUEUED 记录再入队，避免 worker 先消费导致状态停留在 QUEUED。"""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

import api.main as api_main
from _auth import DEFAULT_HEADERS
from api.main import app
from deriv_report.store.mongo import get_db

client = TestClient(app, headers=DEFAULT_HEADERS)


def test_doc_exists_before_enqueue(monkeypatch):
    task_id = f"T-ORDER-{uuid4().hex[:6]}"
    get_db()["dr_tasks"].delete_many({"task_id": task_id})
    seen = {}

    def fake_enqueue(payload, **kwargs):
        doc = get_db()["dr_tasks"].find_one({"task_id": task_id})
        seen["exists"] = doc is not None
        seen["status"] = (doc or {}).get("status")
        return "0-1"

    monkeypatch.setattr(api_main, "enqueue_task", fake_enqueue)
    resp = client.post(
        "/api/tasks",
        json={
            "task_id": task_id,
            "case_bundle_path": "tests/fixtures/real_based/case_bundle_v3.0.json",
            "derivative_bundle_path": "tests/fixtures/real_based/derivative_bundle_v3.0.json",
        },
    )
    assert resp.status_code == 200
    assert seen == {"exists": True, "status": "QUEUED"}
    get_db()["dr_tasks"].delete_many({"task_id": task_id})
