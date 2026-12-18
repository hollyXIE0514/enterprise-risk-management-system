"""HTML 预览与 PDF 同源：章节/小节/图表编号一致（P7 清理遗留）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.render.doc_builder import build_doc_model
from deriv_report.render.html import render_report_html
from deriv_report.render.typst import build_data

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"
TASK = "T-HTML"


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
            "claim_text": "覆盖率 {{mr:CHK-002.coverage_ratio}}，未覆盖敞口 {{mr:CHK-002.uncovered_quantity}}。",
            "claim_type": "MODEL_RESULT",
            "criticality": "BLOCKING",
            "anchor_refs": ["CHK-002.coverage_ratio", "CHK-002.uncovered_quantity"],
        },
        {
            "claim_id": "CLAIM-0002",
            "section_id": "S03",
            "claim_text": "价格上行通过采购成本传导到毛利。",
            "claim_type": "MODEL_INTERPRETATION",
            "criticality": "BLOCKING",
            "anchor_refs": ["CALC-001.price"],
        },
        {
            "claim_id": "CLAIM-0003",
            "section_id": "S12",
            "claim_text": "本报告结论仅为风险管理评估，不构成任何投资或交易建议。",
            "claim_type": "DISCLAIMER",
            "criticality": "BLOCKING",
            "anchor_refs": [],
        },
    ]


def _render(view, claims):
    doc = build_doc_model(view, claims, task_id=TASK, report_date="2026-09-30")
    data = build_data(view, report_date="2026-09-30", task_id=TASK)
    return render_report_html(view, doc, data, TASK)


def test_chapter_and_section_numbering_matches_pdf(view, claims):
    html = _render(view, claims)
    assert "第1章 执行摘要" in html
    assert "第12章 假设、局限与免责" in html
    assert "1.1 风险判断" in html
    assert "S01 " not in html  # 不再出现内部章号


def test_values_are_resolved(view, claims):
    html = _render(view, claims)
    assert "2,280.19" in html  # 与 PDF 相同的显示值


def test_table_has_label(view, claims):
    html = _render(view, claims)
    assert "表 1-1" in html
    assert "关键指标概览" in html


def test_toc_lists_two_levels(view, claims):
    html = _render(view, claims)
    assert "<li class='lv1'>第1章" in html
    assert "<li class='lv2'>1.1" in html


def test_paragraph_indent_style_present(view, claims):
    html = _render(view, claims)
    assert "text-indent:2em" in html
