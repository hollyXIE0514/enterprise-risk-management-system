"""N8 发布幂等：同内容重复发布返回同一份产物（v8-B）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.graph.nodes.n4_render import n4_render
from deriv_report.graph.nodes.n8_publish import n8_publish
from deriv_report.store.mongo import get_db

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"
TASK = "T-PUBLISH-IDEM"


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
            "claim_text": "价格上行通过采购成本传导到毛利，若基差走阔则补偿出现缺口。",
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


def _state(view, claims):
    state = {
        "task_id": TASK,
        "report_type": "HEDGE_STRATEGY_EVAL",
        "logical_view": view.model_dump_json(),
        "claims": [dict(c) for c in claims],
        "sections": [],
        "signature": {"reviewer": "张三", "signed_at": "2026-11-29T00:00:00+00:00"},
        "release_override": {},
    }
    state.update(n4_render(state))
    return state


def test_publish_is_idempotent(view, claims):
    get_db()["dr_reports"].delete_many({"task_id": TASK})
    get_db()["dr_verifications"].delete_many({"task_id": TASK})
    get_db()["dr_audit_packages"].delete_many({"task_id": TASK})

    state = _state(view, claims)
    first = n8_publish(state)
    assert first["output_paths"]["pdf"]
    assert first["output_paths"]["report_version"] == "1.0.0"
    assert "v1.0.0" in first["output_paths"]["pdf"]

    mtime = Path(first["output_paths"]["pdf"]).stat().st_mtime_ns
    second = n8_publish(state)

    assert second["output_paths"]["pdf"] == first["output_paths"]["pdf"]
    assert second["report_hash"] == first["report_hash"]
    assert any("idempotent" in line for line in second["compile_log"])
    assert Path(second["output_paths"]["pdf"]).stat().st_mtime_ns == mtime, "幂等发布不得重写文件"


def test_version_record_saved(view, claims):
    from deriv_report.store.reports import list_versions

    assert "1.0.0" in list_versions(TASK)
    record = get_db()["dr_reports"].find_one({"task_id": TASK, "report_version": "1.0.0"})
    assert record["content_signature"]
    assert record["pdf_sha256"]


def test_content_change_creates_new_version(view, claims):
    """改一段正文后重新发布 → 版本 1.1.0，旧版本目录保留。"""
    get_db()["dr_reports"].delete_many({"task_id": TASK})
    get_db()["dr_verifications"].delete_many({"task_id": TASK})
    get_db()["dr_audit_packages"].delete_many({"task_id": TASK})

    first = n8_publish(_state(view, claims))
    assert first["output_paths"]["report_version"] == "1.0.0"

    modified = [dict(c) for c in claims]
    modified[1]["claim_text"] = "价格上行通过采购成本传导到毛利，若基差走阔则补偿出现缺口，边界取决于基差稳定性。"
    second = n8_publish(_state(view, modified))

    assert second["output_paths"]["report_version"] == "1.1.0"
    assert "v1.1.0" in second["output_paths"]["pdf"]
    assert Path(first["output_paths"]["pdf"]).exists(), "旧版本产物必须保留"
