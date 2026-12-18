"""P4：编辑守卫 E01–E14 测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.contracts.compliance import DISCLAIMER_TEXT
from deriv_report.contracts.doc_model import Block, Column, DocModel, Row, Segment
from deriv_report.render.doc_builder import build_doc_model
from deriv_report.render.typst import build_data
from deriv_report.rules.edit_guard import check_document, find_literal_numbers

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"


@pytest.fixture(scope="module")
def view():
    return build_logical_view(
        json.loads(CASE.read_text(encoding="utf-8")),
        json.loads(DERIV.read_text(encoding="utf-8")),
    )


@pytest.fixture(scope="module")
def claims():
    return [
        {
            "claim_id": "CLAIM-0001",
            "section_id": "S01",
            "role": "lead",
            "claim_text": "覆盖率 {{mr:CHK-002.coverage_ratio}}。",
            "claim_type": "MODEL_RESULT",
            "criticality": "BLOCKING",
            "anchor_refs": ["CHK-002.coverage_ratio"],
        },
        {
            "claim_id": "CLAIM-DISCLAIMER",
            "section_id": "S12",
            "claim_text": DISCLAIMER_TEXT,
            "claim_type": "DISCLAIMER",
            "criticality": "BLOCKING",
            "anchor_refs": [],
        },
    ]


@pytest.fixture(scope="module")
def data(view):
    return build_data(view, report_date="2026-09-30", task_id="T-GUARD")


@pytest.fixture(scope="module")
def doc(view, claims, data):
    return build_doc_model(view, claims, task_id="T-GUARD", report_date="2026-09-30", data=data)


def _para(doc: DocModel, claim_id: str) -> Block:
    return next(b for b in doc.blocks if b.type == "paragraph" and b.claim_id == claim_id)


# ---------------------------------------------------------------------------
# 基线
# ---------------------------------------------------------------------------


def test_clean_document_passes(doc, claims, data):
    report = check_document(doc, claims, data)
    blocking = [f for f in report.findings if f.level == "BLOCKING"]
    assert report.ok, [f.to_dict() for f in blocking]


def test_stats_present(doc, claims, data):
    report = check_document(doc, claims, data)
    assert report.stats["blocks"] == len(doc.blocks)
    assert report.stats["publish"] is False


# ---------------------------------------------------------------------------
# E01
# ---------------------------------------------------------------------------


def test_literal_number_detector():
    assert find_literal_numbers("增长 12.5%") == ["12.5%"]
    assert find_literal_numbers("覆盖 48.00%") == ["48.00%"]
    assert find_literal_numbers("成本 3000 元") == ["3000"]
    assert find_literal_numbers("见 CALC-001 与 2026 年") == []


def test_single_digit_quantity_is_allowed():
    """中文行文里的数量词（1 个百分点 / 3 个月）不算数据。"""
    assert find_literal_numbers("汇率变动 1 个百分点的传导并不线性") == []
    assert find_literal_numbers("比值接近 1 时保护只是抵消成本") == []
    assert find_literal_numbers("未来 3 个月的现金流") == []


def test_e01_blocks_handwritten_number(doc, claims, data):
    dirty = doc.model_copy(deep=True)
    _para(dirty, "CLAIM-0001").segments.append(Segment(t="text", v="，同比增长 12.5%。"))
    report = check_document(dirty, claims, data)
    assert not report.ok
    assert report.by_rule("E01")
    assert report.by_rule("E01")[0].block_id


# ---------------------------------------------------------------------------
# E02 / E03 / E04
# ---------------------------------------------------------------------------


def test_e02_unresolvable_reference(doc, claims, data):
    dirty = doc.model_copy(deep=True)
    _para(dirty, "CLAIM-0001").segments = [
        Segment(t="value", ns="mr", ref="NOPE-999", field="price")
    ]
    report = check_document(dirty, claims, data)
    assert report.by_rule("E02")


def test_e03_chapter_removed(doc, claims, data):
    dirty = doc.model_copy(deep=True)
    dirty.blocks = [b for b in dirty.blocks if b.chapter_id != "S12"]
    report = check_document(dirty, claims, data)
    assert report.by_rule("E03")


def test_e04_disclaimer_rewritten(doc, claims, data):
    dirty = doc.model_copy(deep=True)
    para = _para(dirty, "CLAIM-DISCLAIMER")
    para.segments = [Segment(t="text", v="本报告仅供参考。")]
    report = check_document(dirty, claims, data)
    assert report.by_rule("E04")


def test_e04_disclaimer_deleted(doc, claims, data):
    dirty = doc.model_copy(deep=True)
    dirty.blocks = [b for b in dirty.blocks if b.claim_id != "CLAIM-DISCLAIMER"]
    report = check_document(dirty, claims, data)
    assert report.by_rule("E04")


# ---------------------------------------------------------------------------
# E05 / E06
# ---------------------------------------------------------------------------


def test_e05_missing_number_is_retryable(doc, claims, data):
    dirty = doc.model_copy(deep=True)
    dirty.blocks[0].number = None
    dirty.blocks[0].type = "table"
    dirty.blocks[0].table_id = "tab_x"
    dirty.blocks[0].owner_claim_id = "CLAIM-0001"
    report = check_document(dirty, claims, data)
    assert report.by_rule("E05")
    assert report.by_rule("E05")[0].level == "RETRYABLE"


def test_e06_blocking_claim_deleted(doc, claims, data):
    dirty = doc.model_copy(deep=True)
    # 段落与主责表格都删掉，claim 才真正"被删空"
    dirty.blocks = [
        b
        for b in dirty.blocks
        if b.claim_id != "CLAIM-0001" and b.owner_claim_id != "CLAIM-0001"
    ]
    report = check_document(dirty, claims, data)
    assert report.by_rule("E06")


# ---------------------------------------------------------------------------
# E10 / E11 / E13 / E14
# ---------------------------------------------------------------------------


def test_e10_anchor_ledger_mismatch(doc, claims, data):
    report = check_document(doc, [dict(claims[0], anchor_refs=[]), claims[1]], data)
    assert report.by_rule("E10")


def test_e11_dangling_ref_level_depends_on_publish(doc, claims, data):
    dirty = doc.model_copy(deep=True)
    _para(dirty, "CLAIM-0001").segments.append(
        Segment(t="ref", kind="figure", target="fig_nope")
    )
    draft_report = check_document(dirty, claims, data, publish=False)
    assert draft_report.by_rule("E11")[0].level == "RETRYABLE"

    publish_report = check_document(dirty, claims, data, publish=True)
    assert publish_report.by_rule("E11")[0].level == "BLOCKING"
    assert not publish_report.ok


def test_e13_textualized_cross_reference(doc, claims, data):
    dirty = doc.model_copy(deep=True)
    _para(dirty, "CLAIM-0001").segments.append(Segment(t="text", v="，详见 图 2-1。"))
    report = check_document(dirty, claims, data)
    assert report.by_rule("E13")


def test_e14_table_without_owner(doc, claims, data):
    dirty = doc.model_copy(deep=True)
    table = next(b for b in dirty.tables())
    table.owner_claim_id = None
    report = check_document(dirty, claims, data)
    assert report.by_rule("E14")
