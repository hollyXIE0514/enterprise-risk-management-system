"""进度接口（v9-P3.5）：阶段、worker 存活、阻断数。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from _auth import DEFAULT_HEADERS
from api.main import app
from deriv_report.store.mongo import get_db

client = TestClient(app, headers=DEFAULT_HEADERS)
TASK = "T-PROGRESS-API"


def _seed(status: str = "QUEUED", node: str | None = None) -> None:
    doc = {
        "task_id": TASK,
        "status": status,
        "created_at": datetime.now(timezone.utc) - timedelta(seconds=30),
        "edit_round": 0,
    }
    update = {"$set": doc}
    if node:
        doc["progress"] = {"node": node, "at": datetime.now(timezone.utc)}
    else:
        update["$unset"] = {"progress": ""}
    get_db()["dr_tasks"].update_one({"task_id": TASK}, update, upsert=True)


def test_progress_unknown_task_404():
    get_db()["dr_tasks"].delete_many({"task_id": "T-NOPE"})
    assert client.get("/api/tasks/T-NOPE/progress").status_code == 404


def test_progress_queued_waits_for_worker():
    _seed("QUEUED")
    body = client.get(f"/api/tasks/{TASK}/progress").json()
    assert body["stage"]["key"] == "submit"
    assert body["steps"][0]["state"] == "current"
    assert isinstance(body["worker_alive"], bool)


def test_worker_alive_window():
    from api.main import _worker_alive

    class _Coll:
        def __init__(self, at):
            self.at = at

        def find_one(self, **kwargs):
            return {"at": self.at} if self.at else None

    class _DB:
        def __init__(self, at):
            self.at = at

        def __getitem__(self, name):
            return _Coll(self.at)

    now = datetime.now(timezone.utc)
    assert _worker_alive(_DB(now - timedelta(seconds=10)), now) is True
    assert _worker_alive(_DB(now - timedelta(seconds=600)), now) is False
    assert _worker_alive(_DB(None), now) is False


def test_progress_node_reported():
    _seed("QUEUED", node="n3_debate")
    body = client.get(f"/api/tasks/{TASK}/progress").json()
    assert body["stage"]["key"] == "generating"
    assert body["node"] == "n3_debate"
    assert body["node_label"] == "正反辩论"


def test_progress_counts_live_worker():
    _seed("QUEUED", node="n2_build_claims")
    get_db()["dr_worker_metrics"].insert_one(
        {
            "at": datetime.now(timezone.utc),
            "pending_high": 0,
            "pending_normal": 0,
            "lease_conflicts": 0,
        }
    )
    body = client.get(f"/api/tasks/{TASK}/progress").json()
    assert body["worker_alive"] is True


def test_progress_includes_blocking_from_verification():
    _seed("PUBLISH_BLOCKED")
    get_db()["dr_verifications"].update_one(
        {"task_id": TASK, "stage": "draft", "report_version": "1.0.0"},
        {
            "$set": {
                "task_id": TASK,
                "stage": "draft",
                "report_version": "1.0.0",
                "created_at": datetime.now(timezone.utc),
                "guard": {"blocking": 2, "findings": []},
            }
        },
        upsert=True,
    )
    body = client.get(f"/api/tasks/{TASK}/progress").json()
    assert body["blocking"] == 2
    assert "阻断" in body["detail"]
