"""按需预览：worker 把 doc_model 排版到 preview/，不覆盖已保存版本（v9-P1）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.contracts.doc_model import DocModel
from deriv_report.render.doc_builder import build_doc_model
from deriv_report.store.mongo import get_db
from deriv_report.store.redis import get_stream_client
from worker.main import PREVIEW_LEASE_TMPL, _process_preview

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"
TASK = "T-PREVIEW-NODE"


@pytest.fixture(scope="module")
def view():
    return build_logical_view(
        json.loads(CASE.read_text(encoding="utf-8")),
        json.loads(DERIV.read_text(encoding="utf-8")),
    )


def _seed(view) -> None:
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
    get_db()["dr_tasks"].update_one(
        {"task_id": TASK},
        {
            "$set": {
                "task_id": TASK,
                "status": "REPORT_READY",
                "edit_revision": "rev-x",
                "claims": claims,
                "doc_model": doc.model_dump(mode="json"),
                "case_bundle_path": str(CASE),
                "derivative_bundle_path": str(DERIV),
            }
        },
        upsert=True,
    )


def test_preview_renders_without_touching_saved_version(view):
    _seed(view)
    r = get_stream_client()
    r.delete(PREVIEW_LEASE_TMPL.format(task_id=TASK))

    before = get_db()["dr_tasks"].find_one({"task_id": TASK})
    _process_preview(r, get_db(), "stream-x", "group-x", "test", "0-1", {"task_id": TASK})
    after = get_db()["dr_tasks"].find_one({"task_id": TASK})

    assert after.get("preview_pdf") and Path(after["preview_pdf"]).exists()
    assert after.get("preview_revision")
    assert after.get("preview_error") in (None, "")
    # 已保存版本不受影响
    assert after.get("edit_revision") == before.get("edit_revision")
    assert after.get("doc_model") == before.get("doc_model")
    assert "\\preview\\" in after["preview_pdf"] or "/preview/" in after["preview_pdf"]


def test_preview_with_snapshot_uses_unsaved_blocks(view):
    from deriv_report.store.edit_snapshots import save_snapshot

    _seed(view)
    r = get_stream_client()
    r.delete(PREVIEW_LEASE_TMPL.format(task_id=TASK))

    before = get_db()["dr_tasks"].find_one({"task_id": TASK})
    # 取一份"未保存"的块：删掉所有段落 → 预览版本必然不同于已保存版本
    blocks = [
        b.model_dump(mode="json") for b in DocModel.model_validate(before["doc_model"]).blocks
    ]
    blocks = [b for b in blocks if b.get("type") != "paragraph"]
    save_snapshot(TASK, "snap-1", blocks, actor="tester")

    _process_preview(
        r,
        get_db(),
        "stream-x",
        "group-x",
        "test",
        "0-2",
        {"task_id": TASK, "snapshot_revision": "snap-1"},
    )
    after = get_db()["dr_tasks"].find_one({"task_id": TASK})
    assert after.get("preview_revision")
    assert after.get("preview_revision") != before.get("edit_revision")
    # 已保存版本仍不变
    assert after.get("edit_revision") == before.get("edit_revision")
    assert after.get("doc_model") == before.get("doc_model")
