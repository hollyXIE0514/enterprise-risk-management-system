"""交接包：构建、哈希自校验、落库与 API（P7-3）。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import app
from deriv_report.store.audit_package import (
    build_package,
    canonical_hash,
    load_package,
    save_package,
    verify_package,
)
from deriv_report.store.mongo import get_db

from _auth import DEFAULT_HEADERS

client = TestClient(app, headers=DEFAULT_HEADERS)
TASK = "T-PKG-API"


def _package() -> dict:
    snapshot = {
        "hashes": {"content_sha256": "a" * 64, "pdf_sha256": "b" * 64},
        "signature": {"reviewer": "张三", "signed_at": "2026-11-29T00:00:00+00:00"},
        "guard": {"ok": True, "blocking": 0, "warnings": 0, "by_rule": {}, "findings": []},
        "anchors": {"total": 5, "valid": 5, "rate": 1.0},
        "debate": {"summary": {"support": 2}},
        "removed_claims": [],
        "counts": {"chapters": 12, "paragraphs": 40},
    }
    return build_package(
        task_id=TASK,
        report_version="1.0.0",
        doc={"blocks": [], "task_id": TASK},
        data={"model": {}},
        claims=[{"claim_id": "CLAIM-0001", "anchor_refs": []}],
        snapshot=snapshot,
        release_override={"reviewer": "李四", "reason": "已知悉", "at": "2026-11-29T01:00:00+00:00"},
        sources={"case": {"path": "x.json", "sha256": "c" * 64}},
    )


def test_package_hash_is_self_consistent():
    package = _package()
    assert verify_package(package)
    body = {k: v for k, v in package.items() if k != "package_sha256"}
    assert canonical_hash(body) == package["package_sha256"]


def test_package_tamper_detected():
    package = _package()
    package["report_version"] = "9.9.9"
    assert not verify_package(package)


def test_package_carries_release_override():
    package = _package()
    assert package["release_override"]["reviewer"] == "李四"
    assert package["verification"]["ok"] is True
    assert package["schema"].startswith("derivreport.audit-package/")


def test_save_and_load_roundtrip(tmp_path):
    get_db()["dr_audit_packages"].delete_many({"task_id": TASK})
    package = _package()
    path = save_package(package, tmp_path / "audit-package.json")
    assert path.exists()

    loaded = load_package(TASK)
    assert loaded["package_sha256"] == package["package_sha256"]
    assert "_id" not in loaded

    resp = client.get(f"/api/tasks/{TASK}/audit-package")
    assert resp.status_code == 200
    assert resp.json()["package_sha256"] == package["package_sha256"]


def test_missing_package_404():
    get_db()["dr_audit_packages"].delete_many({"task_id": "T-NO-PKG"})
    resp = client.get("/api/tasks/T-NO-PKG/audit-package")
    assert resp.status_code == 404


def test_download_missing_file_404():
    resp = client.get("/api/tasks/T-NO-PKG/audit-package/download")
    assert resp.status_code == 404


def test_verify_sheet_missing_404():
    resp = client.get("/api/tasks/T-NO-PKG/verify-sheet.pdf")
    assert resp.status_code == 404
