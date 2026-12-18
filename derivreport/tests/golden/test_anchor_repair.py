"""生成期锚点校验与自动修复（v8-C）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deriv_report.graph.nodes import n0_receive_validate, n1_plan_structure
from deriv_report.quality.anchors import (
    anchor_valid_in_catalog,
    anchor_violations,
    autofix_anchors,
    suggest_anchor,
)

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "tests/fixtures/real_based/case_bundle_v3.0.json"
DERIV = ROOT / "tests/fixtures/real_based/derivative_bundle_v3.0.json"


@pytest.fixture(scope="module")
def catalog():
    state = {
        "task_id": "T-ANCHOR",
        "report_type": "HEDGE_STRATEGY_EVAL",
        "input_refs": {"case_bundle_path": str(CASE), "derivative_bundle_path": str(DERIV)},
    }
    for node in (n0_receive_validate, n1_plan_structure):
        state.update(node(state) or {})
    return state["writing_guide"]["field_catalog"]


@pytest.fixture(scope="module")
def sample(catalog):
    run_id, fields = next(iter(catalog["mr"].items()))
    return run_id, fields[0]


def test_canonical_anchor_is_valid(catalog, sample):
    run_id, field = sample
    assert anchor_valid_in_catalog(f"{run_id}.{field}", catalog)


def test_field_case_typo_is_repaired(catalog, sample):
    run_id, field = sample
    typo = f"{run_id}.{field.capitalize()}"
    assert not anchor_valid_in_catalog(typo, catalog)
    assert suggest_anchor(typo, catalog) == f"{run_id}.{field}"


def test_missing_fact_prefix_is_repaired(catalog):
    fact = next(iter(catalog["fact"]))
    bare = fact.replace("FACT-", "", 1)
    assert not anchor_valid_in_catalog(bare, catalog)
    assert suggest_anchor(bare, catalog) == fact


def test_unknown_anchor_has_no_suggestion(catalog):
    assert suggest_anchor("CALC-999.price", catalog) is None
    assert not anchor_valid_in_catalog("CALC-999.price", catalog)


def test_autofix_rewrites_and_reports(catalog, sample):
    run_id, field = sample
    fact = next(iter(catalog["fact"]))
    claims = [
        {
            "claim_id": "CLAIM-0001",
            "anchor_refs": [f"{run_id}.{field.capitalize()}", fact.replace("FACT-", "", 1)],
        }
    ]
    fixes = autofix_anchors(claims, catalog)
    assert claims[0]["anchor_refs"] == [f"{run_id}.{field}", fact]
    assert len(fixes) == 2
    assert anchor_violations(claims, catalog) == []


def test_unfixable_anchor_remains_violation(catalog):
    claims = [{"claim_id": "C", "anchor_refs": ["CALC-999.price"]}]
    fixes = autofix_anchors(claims, catalog)
    assert fixes == []
    assert anchor_violations(claims, catalog) == ["C: 锚点不存在 CALC-999.price"]


def test_hard_violations_flags_bad_placeholder_and_anchor(catalog):
    from deriv_report.claims.builder import _hard_violations

    bad_text = [
        {"claim_id": "A", "claim_text": "见 {{mr:CALC-001.no_such_field}}。", "anchor_refs": []}
    ]
    bad_anchor = [
        {"claim_id": "B", "claim_text": "无占位符。", "anchor_refs": ["CALC-999.price"]}
    ]
    good = [
        {"claim_id": "C", "claim_text": "见 {{mr:CALC-001.price}}。", "anchor_refs": ["CALC-001.price"]}
    ]
    assert _hard_violations(bad_text, catalog)
    assert _hard_violations(bad_anchor, catalog)
    assert _hard_violations(good, catalog) == []


def test_sync_registers_used_but_missing_anchor(catalog):
    """正文用了合法锚点但没登记 → 自动补进 anchor_refs（防 E10）。"""
    from deriv_report.claims.builder import _sync_anchor_refs

    claims = [
        {
            "claim_id": "CLAIM-1",
            "claim_text": "期限参数 {{mr:CALC-001.T}} 决定覆盖窗口。",
            "anchor_refs": [],
        }
    ]
    added = _sync_anchor_refs(claims, catalog)
    assert claims[0]["anchor_refs"] == ["CALC-001.T"]
    assert added and "补登记" in added[0]
