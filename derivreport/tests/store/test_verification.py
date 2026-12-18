"""核查空间：快照构建、落库与读取（P7-2）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.contracts.result import CHAPTER_TITLES
from deriv_report.render.doc_builder import build_doc_model
from deriv_report.render.typst import build_data
from deriv_report.store.verification import (
    build_snapshot,
    load_snapshot,
    save_snapshot,
    to_summary,
)

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"
TASK = "T-VERIFY-STORE"


@pytest.fixture(scope="module")
def view():
    return build_logical_view(
        json.loads(CASE.read_text(encoding="utf-8")),
        json.loads(DERIV.read_text(encoding="utf-8")),
    )


@pytest.fixture(scope="module")
def claims():
    items = [
        {
            "claim_id": f"CLAIM-{i:04d}",
            "section_id": chapter_id,
            "claim_text": "该章说明风险与方案的对应关系。",
            "claim_type": "MODEL_INTERPRETATION",
            "criticality": "BLOCKING",
            "anchor_refs": ["CALC-001.price"],
        }
        for i, chapter_id in enumerate(CHAPTER_TITLES, start=1)
    ]
    items.append(
        {
            "claim_id": f"CLAIM-{len(items) + 1:04d}",
            "section_id": "S12",
            "claim_text": "本报告结论仅为风险管理评估，不构成任何投资或交易建议。",
            "claim_type": "DISCLAIMER",
            "criticality": "BLOCKING",
            "anchor_refs": [],
        }
    )
    return items


@pytest.fixture(scope="module")
def snapshot(view, claims):
    from deriv_report.store.mongo import get_db

    db = get_db()
    db["dr_verifications"].delete_many({"task_id": TASK})

    doc = build_doc_model(view, claims, task_id=TASK, report_date="2026-09-30")
    data = build_data(view, report_date="2026-09-30", task_id=TASK)
    snap = build_snapshot(
        task_id=TASK,
        stage="final",
        report_version="1.0.0",
        claims=claims,
        doc=doc,
        data=data,
        view=view,
        hashes={"content_sha256": "a" * 64, "pdf_sha256": "b" * 64},
        signature={"reviewer": "张三", "signed_at": "2026-11-29T00:00:00+00:00", "report_version": "1.0.0"},
        debate_summary={"support": 1, "challenge": 0, "fail": 0, "candidates": 1},
        debate_records=[{"claim_id": "CLAIM-0001", "verdict": "SUPPORT", "turns": []}],
        removed_claims=[],
        page_map={"B0001": 1},
    )
    save_snapshot(snap)
    yield snap
    db["dr_verifications"].delete_many({"task_id": TASK})


def test_snapshot_shape(snapshot):
    assert snapshot["task_id"] == TASK
    assert snapshot["stage"] == "final"
    assert snapshot["created_at"]
    assert snapshot["counts"]["chapters"] == 12
    assert snapshot["counts"]["claims"] == len(snapshot["provenance"])
    assert snapshot["guard"]["ok"] is True
    assert snapshot["anchors"]["rate"] == 1.0
    assert "prose" in snapshot
    assert snapshot["prose"]["avg_score"] > 0


def test_snapshot_carries_hashes_and_signature(snapshot):
    assert snapshot["hashes"]["content_sha256"] == "a" * 64
    assert snapshot["signature"]["reviewer"] == "张三"


def test_load_roundtrip(snapshot):
    loaded = load_snapshot(TASK, "final")
    assert loaded["task_id"] == TASK
    assert loaded["guard"]["ok"] is True
    assert "removed_claims" in loaded


def test_load_prefers_final(snapshot):
    loaded = load_snapshot(TASK)
    assert loaded["stage"] == "final"


def test_upsert_overwrites_same_stage(view, claims, snapshot):
    doc = build_doc_model(view, claims, task_id=TASK, report_date="2026-09-30")
    data = build_data(view, report_date="2026-09-30", task_id=TASK)
    updated = build_snapshot(
        task_id=TASK,
        stage="draft",
        report_version="0.9.0",
        claims=claims,
        doc=doc,
        data=data,
        view=view,
    )
    save_snapshot(updated)
    save_snapshot(updated)

    from deriv_report.store.mongo import get_db

    count = get_db()["dr_verifications"].count_documents({"task_id": TASK, "stage": "draft"})
    assert count == 1


def test_missing_snapshot_returns_none():
    assert load_snapshot("T-NOT-EXIST", "final") is None


def test_summary_is_small(snapshot):
    summary = to_summary(snapshot)
    assert summary["ok"] is True
    assert summary["anchors"] if "anchors" in summary else True
    assert "findings" not in json.dumps(summary)
