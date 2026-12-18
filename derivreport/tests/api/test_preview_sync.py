"""同步预览（v9.1-A）：渲染已保存版本，预览版本必须等于已保存版本。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from _auth import DEFAULT_HEADERS
from api.main import app
from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.graph.nodes.n7b_apply_edit import revision_of_payload
from deriv_report.render.doc_builder import build_doc_model
from deriv_report.store.mongo import get_db

client = TestClient(app, headers=DEFAULT_HEADERS)
ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"
TASK = "T-PREVIEW-SYNC"


@pytest.fixture(scope="module")
def view():
    return build_logical_view(
        json.loads(CASE.read_text(encoding="utf-8")),
        json.loads(DERIV.read_text(encoding="utf-8")),
    )


@pytest.fixture()
def seeded(view):
    claims = [
        {
            "claim_id": "CLAIM-0001",
            "section_id": "S01",
            "claim_text": "覆盖率 {{mr:CHK-002.coverage_ratio}}。",
            "claim_type": "MODEL_RESULT",
            "criticality": "BLOCKING",
            "anchor_refs": ["CHK-002.coverage_ratio"],
        }
    ]
    doc = build_doc_model(view, claims, task_id=TASK, report_date="2026-09-30")
    doc_payload = doc.model_dump(mode="json")
    revision = revision_of_payload(doc_payload)
    get_db()["dr_tasks"].update_one(
        {"task_id": TASK},
        {
            "$set": {
                "task_id": TASK,
                "status": "REPORT_READY",
                "edit_revision": revision,
                "claims": claims,
                "doc_model": doc_payload,
                "case_bundle_path": str(CASE),
                "derivative_bundle_path": str(DERIV),
                "preview_revision": "",
                "preview_pdf": "",
            }
        },
        upsert=True,
    )
    return revision


def test_sync_preview_matches_saved_revision(seeded):
    resp = client.post(f"/api/tasks/{TASK}/draft/preview")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "READY"
    assert body["preview_revision"] == seeded
    assert body["edit_revision"] == seeded

    task = get_db()["dr_tasks"].find_one({"task_id": TASK})
    assert task["preview_revision"] == task["edit_revision"]
    assert Path(task["preview_pdf"]).exists()


def test_download_after_sync_preview(seeded):
    client.post(f"/api/tasks/{TASK}/draft/preview")
    resp = client.get(f"/api/tasks/{TASK}/draft-pdf?download=1")
    assert resp.status_code == 200
    assert resp.headers["content-disposition"].startswith("attachment")


def test_sync_preview_requires_doc_model(seeded):
    get_db()["dr_tasks"].update_one({"task_id": TASK}, {"$set": {"doc_model": None}})
    assert client.post(f"/api/tasks/{TASK}/draft/preview").status_code == 409


def test_preview_revision_uses_saved_revision_even_for_legacy_hash(seeded):
    """历史任务的 edit_revision 可能是旧哈希语义；预览应直接沿用已保存版本号。"""
    get_db()["dr_tasks"].update_one(
        {"task_id": TASK}, {"$set": {"edit_revision": "legacy-hash-123"}}
    )
    resp = client.post(f"/api/tasks/{TASK}/draft/preview")
    assert resp.status_code == 200
    assert resp.json()["preview_revision"] == "legacy-hash-123"
    task = get_db()["dr_tasks"].find_one({"task_id": TASK})
    assert task["preview_revision"] == "legacy-hash-123"
