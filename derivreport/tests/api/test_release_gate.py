"""B 方案：发布态存在 BLOCKING 时，approve 必须知情放行（P7-3）。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import app
from deriv_report.store.mongo import get_db
from deriv_report.store.verification import save_snapshot

from _auth import DEFAULT_HEADERS

client = TestClient(app, headers=DEFAULT_HEADERS)
TASK = "T-GATE-API"


def _seed(blocking: int) -> None:
    get_db()["dr_verifications"].delete_many({"task_id": TASK})
    get_db()["dr_reviews"].delete_many({"task_id": TASK})
    findings = (
        [
            {
                "rule": "E10",
                "level": "BLOCKING",
                "message": "正文引用了未登记锚点：['CASE-A01.shock_magnitude']",
                "block_id": None,
                "claim_id": "CLAIM-0003",
                "hint": "",
            }
        ]
        if blocking
        else []
    )
    save_snapshot(
        {
            "task_id": TASK,
            "stage": "draft",
            "report_version": "1.0.0",
            "created_at": "2026-11-29T00:00:00+00:00",
            "hashes": {},
            "signature": None,
            "guard": {
                "ok": not blocking,
                "blocking": blocking,
                "warnings": 0,
                "by_rule": {"E10": blocking} if blocking else {},
                "findings": findings,
            },
            "anchors": {"total": 1, "valid": 1, "rate": 1.0, "invalid": [], "claims_without_anchor": []},
            "debate": {"summary": {}, "records": []},
            "removed_claims": [],
            "provenance": [],
            "page_map": {},
            "counts": {"claims": 1, "chapters": 12, "paragraphs": 1, "tables": 0, "figures": 0},
        }
    )


def test_approve_blocked_without_force():
    _seed(blocking=1)
    resp = client.post(f"/api/tasks/{TASK}/review?decision=approve", json={"reviewer": "张三"})
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert detail["blocked"] is True
    assert detail["findings"][0]["rule"] == "E10"


def test_approve_with_force_release():
    _seed(blocking=1)
    resp = client.post(
        f"/api/tasks/{TASK}/review?decision=approve&force=true&reason=已知悉并接受",
        json={"reviewer": "张三"},
    )
    assert resp.status_code == 200
    assert resp.json()["force_release"] is True

    review = get_db()["dr_reviews"].find_one({"task_id": TASK})
    assert review["force_release"] is True
    assert "已知悉" in review["release_reason"]


def test_approve_clean_passes_without_force():
    _seed(blocking=0)
    resp = client.post(f"/api/tasks/{TASK}/review?decision=approve", json={"reviewer": "张三"})
    assert resp.status_code == 200
    assert resp.json()["force_release"] is False


def test_reject_never_blocked():
    _seed(blocking=1)
    resp = client.post(
        f"/api/tasks/{TASK}/review?decision=reject",
        json={"reviewer": "张三", "feedback": "补齐锚点"},
    )
    assert resp.status_code == 200
