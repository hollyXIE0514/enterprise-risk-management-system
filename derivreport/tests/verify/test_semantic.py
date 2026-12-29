"""引用语义核验（v8-E）：证据包、聚合、N5 阻断策略。"""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.verify.semantic import _clean_reason, aggregate, build_payload

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"

n5_module = importlib.import_module("deriv_report.graph.nodes.n5_verify")


@pytest.fixture(scope="module")
def view():
    return build_logical_view(
        json.loads(CASE.read_text(encoding="utf-8")),
        json.loads(DERIV.read_text(encoding="utf-8")),
    )


def test_reason_numbers_are_stripped():
    assert "12" not in _clean_reason("价格上行 12% 时赔付覆盖成本")
    assert "覆盖率" in _clean_reason("覆盖率 48.00% 偏低")


def test_payload_carries_evidence_types(view):
    claims = [
        {
            "claim_id": "C1",
            "section_id": "S01",
            "claim_text": "覆盖率 {{mr:CHK-002.coverage_ratio}}。",
            "anchor_refs": ["CHK-002.coverage_ratio"],
        },
        {
            "claim_id": "C2",
            "section_id": "S05",
            "claim_text": "案例企业未使用衍生品。",
            "anchor_refs": ["CASE-A01"],
        },
    ]
    payload = build_payload(claims, view)
    kinds = {item["kind"] for entry in payload for item in entry["evidence"]}
    assert "model_field" in kinds
    assert "case" in kinds
    assert payload[0]["evidence"][0]["ref"] == "CHK-002.coverage_ratio"


def test_aggregate_ratio():
    out = aggregate(
        [
            {"claim_id": "A", "verdict": "SUPPORTED"},
            {"claim_id": "B", "verdict": "UNSUPPORTED"},
            {"claim_id": "C", "verdict": "WEAK"},
            {"claim_id": "D", "verdict": "weird"},
        ]
    )
    assert out["supported"] == 1 and out["weak"] == 2 and out["unsupported"] == 1
    assert out["unsupported_ratio"] == 0.25


def _state(view, claims):
    return {
        "task_id": "T-SEM",
        "report_type": "HEDGE_STRATEGY_EVAL",
        "logical_view": view.model_dump_json(),
        "claims": claims,
        "online_mode": True,
        "model_writing": True,
    }


def test_n5_advisory_by_default(view, monkeypatch):
    monkeypatch.setattr(
        n5_module,
        "verify_claims",
        lambda claims, view, task_id="": {
            "engine": "llm",
            "total": 2,
            "supported": 1,
            "weak": 0,
            "unsupported": 1,
            "unsupported_ratio": 0.5,
            "results": [{"claim_id": "C1", "verdict": "UNSUPPORTED", "reason": "证据不符"}],
        },
    )
    monkeypatch.setattr(n5_module.settings, "SEMANTIC_BLOCK_RATIO", 0.0)
    monkeypatch.setattr(n5_module.settings, "SEMANTIC_ENABLED", True)
    claims = [
        {"claim_id": "C1", "section_id": "S01", "claim_text": "覆盖率 {{mr:CHK-002.coverage_ratio}}。",
         "claim_type": "MODEL_RESULT", "criticality": "BLOCKING", "anchor_refs": ["CHK-002.coverage_ratio"]}
    ]
    patch = n5_module.n5_verify(_state(view, claims))
    assert patch["semantic"]["unsupported"] == 1
    assert all(r["rule_id"] != "N5_SEMANTIC" for r in patch["blocking"])


def test_n5_blocks_when_threshold_reached(view, monkeypatch):
    monkeypatch.setattr(
        n5_module,
        "verify_claims",
        lambda claims, view, task_id="": {
            "engine": "llm",
            "total": 1,
            "supported": 0,
            "weak": 0,
            "unsupported": 1,
            "unsupported_ratio": 1.0,
            "results": [{"claim_id": "C1", "verdict": "UNSUPPORTED", "reason": "证据不符"}],
        },
    )
    monkeypatch.setattr(n5_module.settings, "SEMANTIC_BLOCK_RATIO", 0.5)
    monkeypatch.setattr(n5_module.settings, "SEMANTIC_ENABLED", True)
    claims = [
        {"claim_id": "C1", "section_id": "S01", "claim_text": "覆盖率 {{mr:CHK-002.coverage_ratio}}。",
         "claim_type": "MODEL_RESULT", "criticality": "BLOCKING", "anchor_refs": ["CHK-002.coverage_ratio"]}
    ]
    patch = n5_module.n5_verify(_state(view, claims))
    assert any(r["rule_id"] == "N5_SEMANTIC" for r in patch["blocking"])


def test_n5_skips_without_claims(view, monkeypatch):
    monkeypatch.setattr(n5_module.settings, "SEMANTIC_ENABLED", True)
    patch = n5_module.n5_verify(_state(view, []))
    assert patch["semantic"]["engine"] == "skipped"
