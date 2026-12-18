"""审核反馈沉淀（v8-F）。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from _auth import auth_header
from api.main import app
from deriv_report.store.mongo import get_db

client = TestClient(app, headers=auth_header(name="张三"))
TASK = "T-FEEDBACK-API"


def _clean():
    get_db()["dr_feedback"].delete_many({"task_id": TASK})
    get_db()["dr_reviews"].delete_many({"task_id": TASK})
    get_db()["dr_reviews"].insert_one({"task_id": TASK, "round": 1})


def test_reject_writes_feedback():
    _clean()
    resp = client.post(
        f"/api/tasks/{TASK}/review?decision=reject",
        json={"feedback": "第 7 章缺边界条件", "targets": ["S07"], "claim_ids": ["CLAIM-0007"]},
    )
    assert resp.status_code == 200

    rows = list(get_db()["dr_feedback"].find({"task_id": TASK}))
    assert len(rows) == 1
    assert rows[0]["decision"] == "reject"
    assert rows[0]["targets"] == ["S07"]
    assert rows[0]["claim_ids"] == ["CLAIM-0007"]
    assert rows[0]["reviewer"] == "张三"


def test_force_release_marked():
    _clean()
    resp = client.post(
        f"/api/tasks/{TASK}/review?decision=approve&force=true&reason=已知悉",
        json={},
    )
    assert resp.status_code == 200
    row = get_db()["dr_feedback"].find_one({"task_id": TASK})
    assert row["decision"] == "force_release"
    assert "已知悉" in row["feedback"]


def test_feedback_endpoint():
    _clean()
    client.post(
        f"/api/tasks/{TASK}/review?decision=reject",
        json={"feedback": "证据不足", "targets": ["S03"]},
    )
    resp = client.get(f"/api/tasks/{TASK}/feedback")
    assert resp.status_code == 200
    assert resp.json()["feedback"][0]["feedback"] == "证据不足"
