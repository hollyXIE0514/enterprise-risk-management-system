"""草稿 PDF：预览 inline、下载需版本一致（v9-P0/P1）。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from _auth import DEFAULT_HEADERS
from api.main import app
from deriv_report.store.mongo import get_db

client = TestClient(app, headers=DEFAULT_HEADERS)
TASK = "T-PDF-INLINE"


def _seed(tmp_path: Path, *, edit_rev: str = "r1", preview_rev: str = "r1") -> str:
    pdf = tmp_path / "preview.pdf"
    pdf.write_bytes(b"%PDF-1.4\n% fake\n")
    get_db()["dr_tasks"].update_one(
        {"task_id": TASK},
        {
            "$set": {
                "task_id": TASK,
                "status": "REPORT_READY",
                "edit_revision": edit_rev,
                "preview_revision": preview_rev,
                "preview_pdf": str(pdf),
                "output_paths": {"draft_pdf": str(pdf)},
            }
        },
        upsert=True,
    )
    return str(pdf)


def test_draft_pdf_is_inline_by_default(tmp_path):
    _seed(tmp_path)
    resp = client.get(f"/api/tasks/{TASK}/draft-pdf")
    assert resp.status_code == 200
    assert resp.headers["content-disposition"] == "inline"
    assert resp.content.startswith(b"%PDF")


def test_download_requires_preview(tmp_path):
    _seed(tmp_path, preview_rev="")
    resp = client.get(f"/api/tasks/{TASK}/draft-pdf?download=1")
    assert resp.status_code == 409
    assert "预览" in str(resp.json()["detail"])


def test_download_rejects_stale_preview(tmp_path):
    _seed(tmp_path, edit_rev="r2", preview_rev="r1")
    resp = client.get(f"/api/tasks/{TASK}/draft-pdf?download=1")
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert detail["preview_revision"] == "r1"
    assert detail["edit_revision"] == "r2"


def test_download_ok_when_versions_match(tmp_path):
    _seed(tmp_path, edit_rev="r9", preview_rev="r9")
    resp = client.get(f"/api/tasks/{TASK}/draft-pdf?download=1")
    assert resp.status_code == 200
    assert resp.headers["content-disposition"].startswith("attachment")


def test_missing_file_404():
    get_db()["dr_tasks"].update_one(
        {"task_id": "T-PDF-NONE"},
        {"$set": {"task_id": "T-PDF-NONE", "edit_revision": "x", "preview_revision": "x"}},
        upsert=True,
    )
    resp = client.get("/api/tasks/T-PDF-NONE/draft-pdf")
    assert resp.status_code == 404
