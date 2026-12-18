"""质量度量与锚点解析的单元测试（离线）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import build_logical_view
from deriv_report.quality.anchors import anchor_ok, anchor_stats, needs_anchor, normalize_anchor
from deriv_report.quality.metrics import claim_metrics, compare_metrics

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
def resolver(view):
    from deriv_report.render.placeholders import PlaceholderResolver

    return PlaceholderResolver(view)


# ---------------------------------------------------------------------------
# 锚点归一化与校验
# ---------------------------------------------------------------------------


def test_normalize_infers_namespace_from_prefix():
    assert normalize_anchor("FACT-FIN-001")[0] == "fact"
    assert normalize_anchor("CASE-A01.shock_magnitude")[0] == "case"
    assert normalize_anchor("EV-001.title")[0] == "ctx"
    assert normalize_anchor("CALC-001.price")[0] == "mr"
    assert normalize_anchor("{{mr:CALC-001.price}}") == ("mr", "CALC-001.price")


def test_anchor_ok_accepts_three_notations(resolver, view):
    paths = {p.path_id for p in view.risk_paths}
    assert anchor_ok("FACT-FIN-001", resolver, paths)
    assert anchor_ok("{{fact:FACT-FIN-001}}", resolver, paths)
    assert anchor_ok("fact:FACT-FIN-001", resolver, paths)


def test_anchor_ok_rejects_unknown(resolver, view):
    paths = {p.path_id for p in view.risk_paths}
    assert not anchor_ok("FACT-NOPE-999", resolver, paths)
    assert not anchor_ok("{{mr:CALC-001.TypoField}}", resolver, paths)
    assert not anchor_ok("", resolver, paths)


def test_needs_anchor_exemptions():
    assert needs_anchor({"claim_type": "DISCLAIMER"}) is False
    assert needs_anchor({"claim_type": "MODEL_INTERPRETATION", "role": "lead"}) is False
    assert needs_anchor({"claim_type": "MODEL_INTERPRETATION", "role": "body"}) is True
    assert needs_anchor({"claim_type": "FACT", "role": "lead"}) is True


def test_anchor_stats_counts_and_rate(view):
    claims = [
        {"claim_id": "A", "claim_type": "FACT", "role": "body", "anchor_refs": ["FACT-FIN-001"]},
        {"claim_id": "B", "claim_type": "FACT", "role": "body", "anchor_refs": []},
        {"claim_id": "C", "claim_type": "MODEL_INTERPRETATION", "role": "lead", "anchor_refs": []},
    ]
    stats = anchor_stats(claims, view)
    assert stats["total"] == 1 and stats["valid"] == 1
    assert stats["rate"] == 1.0
    assert stats["claims_without_anchor"] == ["B"]


# ---------------------------------------------------------------------------
# 指标与比对
# ---------------------------------------------------------------------------


def test_metrics_detect_literal_numbers(view):
    claims = [
        {
            "claim_id": "X",
            "section_id": "S01",
            "claim_text": "覆盖率提升 20% 至 30%。",
            "claim_type": "MODEL_RESULT",
            "role": "body",
            "anchor_refs": ["CHK-002.coverage_ratio"],
        }
    ]
    metrics = claim_metrics(claims, view)
    assert metrics["literal_number_count"] == 1
    assert "20%" in metrics["literal_number_claims"][0]


def test_metrics_detect_duplicates_and_bad_types(view):
    claims = [
        {"claim_id": "X", "section_id": "S01", "claim_text": "a", "claim_type": "FACT"},
        {"claim_id": "X", "section_id": "S02", "claim_text": "b", "claim_type": "WEIRD"},
    ]
    metrics = claim_metrics(claims, view)
    assert metrics["duplicate_claim_ids"] == ["X"]
    assert metrics["invalid_claim_types"] == ["WEIRD"]


def _baseline():
    return {
        "count": 100,
        "sections_covered": [f"S{i:02d}" for i in range(1, 14)],
        "anchor_rate": 1.0,
        "length_avg": 300.0,
        "literal_number_count": 0,
        "duplicate_claim_ids": [],
        "invalid_claim_types": [],
        "claims_without_anchor": 0,
    }


def _current(**over):
    base = dict(_baseline())
    base.update(over)
    return base


def test_compare_passes_when_within_tolerance():
    assert compare_metrics(_baseline(), _current()) == []


def test_compare_flags_count_drift():
    problems = compare_metrics(_baseline(), _current(count=150))
    assert any("数量漂移" in p for p in problems)


def test_compare_flags_section_regression():
    problems = compare_metrics(
        _baseline(), _current(sections_covered=[f"S{i:02d}" for i in range(1, 12)])
    )
    assert any("章节覆盖回退" in p for p in problems)


def test_compare_flags_anchor_drop():
    problems = compare_metrics(_baseline(), _current(anchor_rate=0.9))
    assert any("锚点可解析率下降" in p for p in problems)


def test_compare_flags_hallucinated_numbers():
    problems = compare_metrics(_baseline(), _current(literal_number_count=2))
    assert any("裸数字" in p for p in problems)


def test_compare_flags_uniqueness_and_anchorless():
    problems = compare_metrics(
        _baseline(), _current(duplicate_claim_ids=["X"], claims_without_anchor=3)
    )
    joined = " ".join(problems)
    assert "claim_id 重复" in joined
    assert "无锚点主张" in joined
