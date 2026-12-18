"""规则引擎测试：基线全过 + 逆向包逐类拦截。"""

import json
from pathlib import Path

import pytest

from deriv_report.adapters.upstream_v3 import ContractViolationError, build_logical_view
from deriv_report.rules import blocking, run_rules

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "tests" / "fixtures" / "real_based"
REVERSE = ROOT / "data" / "reverse"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _clean_case() -> dict:
    return _load(GOLDEN / "case_bundle_v3.0.json")


def _clean_deriv() -> dict:
    return _load(GOLDEN / "derivative_bundle_v3.0.json")


def _ctx(case: dict, deriv: dict) -> dict:
    try:
        view = build_logical_view(case, deriv)
    except ContractViolationError:
        view = None
    return {"view": view, "case_bundle": case, "derivative_bundle": deriv}


def test_golden_passes_all_rules():
    ctx = _ctx(_clean_case(), _clean_deriv())
    assert ctx["view"] is not None
    assert blocking(run_rules(ctx)) == []


# 10 类逆向包（N0 入口层 + N5 核验层规则全部可拦截）
_N0_CATCHABLE = [
    "RV-01_fake_fact_value",
    "RV-02_case_transferability_mismatch",
    "RV-03_out_of_range_vol",
    "RV-04_missing_required",
    "RV-05_full_hedge_no_lock",
    "RV-06_direction_conflict",
    "RV-07_stale_generation",
    "RV-08_schema_version",
    "RV-09_scenario_not_computable",
    "RV-10_outcome_not_success",
]


def _is_case(bundle: dict) -> bool:
    return "profile" in bundle


@pytest.mark.parametrize("name", _N0_CATCHABLE)
def test_reverse_package_blocked(name):
    rv = _load(REVERSE / f"{name}.json")
    if _is_case(rv):
        case, deriv = rv, _clean_deriv()
    else:
        case, deriv = _clean_case(), rv
    ctx = _ctx(case, deriv)
    blk = blocking(run_rules(ctx))
    assert blk, f"{name} 未触发任何 BLOCKING 规则"
