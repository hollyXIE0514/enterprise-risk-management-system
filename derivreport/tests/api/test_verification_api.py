"""核查空间 API：查询与页面（P7-2）。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import app
from deriv_report.store.mongo import get_db
from deriv_report.store.verification import save_snapshot

from _auth import DEFAULT_HEADERS

client = TestClient(app, headers=DEFAULT_HEADERS)
TASK = "T-VERIFY-API"


def _seed(stage: str = "final") -> None:
    get_db()["dr_verifications"].delete_many({"task_id": TASK})
    save_snapshot(
        {
            "task_id": TASK,
            "stage": stage,
            "report_version": "1.0.0",
            "created_at": "2026-11-29T00:00:00+00:00",
            "hashes": {"content_sha256": "a" * 64, "pdf_sha256": "b" * 64},
            "signature": {"reviewer": "张三", "signed_at": "2026-11-29T00:00:00+00:00"},
            "guard": {"ok": True, "blocking": 0, "warnings": 0, "by_rule": {}, "findings": []},
            "anchors": {"total": 10, "valid": 10, "rate": 1.0, "invalid": [], "claims_without_anchor": []},
            "debate": {"summary": {"support": 1}, "records": []},
            "removed_claims": [],
            "provenance": [{"claim_id": "CLAIM-0001", "section_id": "S01", "claim_type": "FACT", "refs": ["CALC-001.price"]}],
            "page_map": {"B0001": 1},
            "counts": {"claims": 1, "chapters": 12, "paragraphs": 1, "tables": 0, "figures": 0},
        }
    )


def test_get_verification_ok():
    _seed()
    resp = client.get(f"/api/tasks/{TASK}/verification")
    assert resp.status_code == 200
    body = resp.json()
    assert body["guard"]["ok"] is True
    assert body["hashes"]["pdf_sha256"] == "b" * 64
    assert "_id" not in body


def test_get_verification_by_stage():
    _seed("draft")
    resp = client.get(f"/api/tasks/{TASK}/verification?stage=draft")
    assert resp.status_code == 200
    assert resp.json()["stage"] == "draft"


def test_get_verification_rejects_bad_stage():
    resp = client.get(f"/api/tasks/{TASK}/verification?stage=weird")
    assert resp.status_code == 400


def test_get_verification_404():
    get_db()["dr_verifications"].delete_many({"task_id": "T-NONE"})
    resp = client.get("/api/tasks/T-NONE/verification")
    assert resp.status_code == 404


def test_verify_page_served_or_missing_bundle():
    resp = client.get(f"/verify/{TASK}")
    # 已构建前端时 200；未构建时 404（提示执行 npm run build）
    assert resp.status_code in (200, 404)
