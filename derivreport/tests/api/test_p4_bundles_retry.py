"""P4：bundle 下拉、失败重试、下载审计。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import api.main as api_main
from _auth import DEFAULT_HEADERS
from api.main import app
from deriv_report.store.mongo import get_db

client = TestClient(app, headers=DEFAULT_HEADERS)
TASK = "T-P4-FAILED"


def _seed_failed() -> None:
    db = get_db()
    db["dr_tasks"].delete_many({"task_id": TASK})
    db["dr_audit_log"].delete_many({"task_id": TASK})
    db["dr_tasks"].insert_one(
        {
            "task_id": TASK,
            "status": "SYSTEM_ERROR",
            "outcome": "SYSTEM_ERROR",
            "case_bundle_path": "tests/fixtures/real_based/case_bundle_v3.0.json",
            "derivative_bundle_path": "tests/fixtures/real_based/derivative_bundle_v3.0.json",
            "report_type": "HEDGE_STRATEGY_EVAL",
        }
    )


def test_bundles_listed():
    body = client.get("/api/bundles").json()
    paths = [b["case_bundle_path"] for b in body["bundles"]]
    assert any("data/bundles/inbox/" in p and p.endswith("case_bundle.json") for p in paths)
    assert all(b["derivative_bundle_path"] for b in body["bundles"])


def test_retry_creates_new_task(monkeypatch):
    _seed_failed()
    monkeypatch.setattr(api_main, "enqueue_task", lambda *a, **k: "0-1")
    resp = client.post(f"/api/tasks/{TASK}/retry")
    assert resp.status_code == 200
    body = resp.json()
    assert body["retry_of"] == TASK
    assert body["task_id"].startswith(f"{TASK}-r")

    new_doc = get_db()["dr_tasks"].find_one({"task_id": body["task_id"]})
    assert new_doc["status"] == "QUEUED"
    log = get_db()["dr_audit_log"].find_one({"task_id": body["task_id"], "action": "retry"})
    assert log is not None
    get_db()["dr_tasks"].delete_many({"task_id": body["task_id"]})


def test_retry_unknown_task_404():
    get_db()["dr_tasks"].delete_many({"task_id": "T-NO-SUCH"})
    assert client.post("/api/tasks/T-NO-SUCH/retry").status_code == 404


def test_draft_download_is_audited(tmp_path: Path):
    pdf = tmp_path / "preview.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    get_db()["dr_tasks"].update_one(
        {"task_id": "T-P4-DL"},
        {
            "$set": {
                "task_id": "T-P4-DL",
                "status": "REPORT_READY",
                "edit_revision": "r1",
                "preview_revision": "r1",
                "preview_pdf": str(pdf),
                "output_paths": {"draft_pdf": str(pdf)},
            }
        },
        upsert=True,
    )
    get_db()["dr_audit_log"].delete_many({"task_id": "T-P4-DL"})

    resp = client.get("/api/tasks/T-P4-DL/draft-pdf?download=1")
    assert resp.status_code == 200
    logs = list(get_db()["dr_audit_log"].find({"task_id": "T-P4-DL", "action": "download_draft"}))
    assert len(logs) == 1
    assert logs[0]["version"] == "r1"
