"""P4：N7b 应用编辑节点测试（乐观锁 + 重编号 + 守卫 + 不落脏文档）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.contracts.compliance import DISCLAIMER_TEXT
from deriv_report.contracts.doc_model import Segment
from deriv_report.graph.nodes.n7b_apply_edit import n7b_apply_edit
from deriv_report.render.doc_builder import build_doc_model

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
def doc(view, claims):
    return build_doc_model(view, claims, task_id="T-N7B", report_date="2026-09-30")


@pytest.fixture
def base_state(view, claims, doc):
    return {
        "task_id": "T-N7B",
        "logical_view": view.model_dump_json(),
        "claims": claims,
        "doc_model": doc.model_dump(),
        "edit_revision": "rev-base",
        "edit_round": 0,
    }


def _blocks(doc) -> list[dict]:
    return [b.model_dump() for b in doc.blocks]


def _edit_paragraph(blocks: list[dict], claim_id: str, new_text: str) -> list[dict]:
    for block in blocks:
        if block["type"] == "paragraph" and block.get("claim_id") == claim_id:
            block["segments"] = [{"t": "text", "v": new_text}]
            return blocks
    raise AssertionError("未找到目标段落")


# ---------------------------------------------------------------------------
# 正常编辑
# ---------------------------------------------------------------------------


def test_no_payload_runs_guard_and_passes(base_state):
    patch = n7b_apply_edit(base_state)
    assert patch["edit_ok"] is True
    assert patch["edit_report"]["ok"] is True
    assert patch["edit_round"] == 1


def test_text_edit_changes_revision(base_state, doc):
    blocks = _edit_paragraph(_blocks(doc), "CLAIM-0001", "本期覆盖率保持稳定，详见关键指标表。")
    patch = n7b_apply_edit({**base_state, "edit_payload": {"blocks": blocks}})
    assert patch["edit_ok"] is True
    assert patch["edit_revision"] != "rev-base"
    assert patch["doc_model"]["blocks"]


def test_numbering_is_recomputed_after_deleting_figure(base_state, doc):
    """同章两张图，删掉第一张后，第二张应重排为 2-1。"""
    blocks = _blocks(doc)
    s02_fig = next(b for b in blocks if b["type"] == "figure" and b["chapter_id"] == "S02")
    extra = dict(s02_fig)
    extra["block_id"] = "B9999"
    extra["chart_id"] = "fig_s02_extra"
    extra["src"] = "assets/fig_s02_extra.svg"
    blocks.insert(blocks.index(s02_fig) + 1, extra)

    patch = n7b_apply_edit({**base_state, "edit_payload": {"blocks": blocks}})
    assert patch["edit_ok"] is True, patch["edit_report"]
    assert patch["numbering"]["figure:fig_s02"] == "图 2-1"
    assert patch["numbering"]["figure:fig_s02_extra"] == "图 2-2"

    kept = [b for b in patch["doc_model"]["blocks"] if b["block_id"] != s02_fig["block_id"]]
    patch2 = n7b_apply_edit(
        {
            **base_state,
            "doc_model": patch["doc_model"],
            "edit_revision": patch["edit_revision"],
            "edit_payload": {"blocks": kept},
        }
    )
    assert patch2["edit_ok"] is True, patch2["edit_report"]
    assert patch2["numbering"]["figure:fig_s02_extra"] == "图 2-1"


# ---------------------------------------------------------------------------
# 拒绝路径
# ---------------------------------------------------------------------------


def test_literal_number_is_rejected_and_doc_untouched(base_state, doc):
    blocks = _edit_paragraph(_blocks(doc), "CLAIM-0001", "覆盖率提升至 52.3%。")
    patch = n7b_apply_edit({**base_state, "edit_payload": {"blocks": blocks}})
    assert patch["edit_ok"] is False
    assert any(f["rule"] == "E01" for f in patch["edit_report"]["findings"])
    assert "doc_model" not in patch, "守卫未通过时不得写入文档模型"
    assert patch["edit_revision"] == "rev-base"


def test_stale_revision_is_rejected(base_state, doc):
    patch = n7b_apply_edit(
        {
            **base_state,
            "edit_payload": {"base_revision": "rev-old", "blocks": _blocks(doc)},
        }
    )
    assert patch["edit_ok"] is False
    assert patch["edit_report"]["findings"][0]["rule"] == "E00"


def test_invalid_block_payload_is_rejected(base_state):
    patch = n7b_apply_edit({**base_state, "edit_payload": {"blocks": [{"oops": 1}]}})
    assert patch["edit_ok"] is False
    assert patch["edit_report"]["findings"][0]["rule"] == "E00"


def test_disclaimer_rewrite_is_rejected(base_state, doc):
    blocks = _edit_paragraph(_blocks(doc), "CLAIM-DISCLAIMER", "本报告仅供参考，不构成建议。")
    patch = n7b_apply_edit({**base_state, "edit_payload": {"blocks": blocks}})
    assert patch["edit_ok"] is False
    assert any(f["rule"] == "E04" for f in patch["edit_report"]["findings"])
