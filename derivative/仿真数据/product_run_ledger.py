"""Join 57 enterprise structural fixtures with isolated calculation vectors.

The join is an inventory and regression harness. It does not map those v2
terms into production model parameters or authorize a product route.
"""

from __future__ import annotations

import copy
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / "backend")]

from combination_family_fixture import build_cases as combination_cases, broken_case as broken_combination
from combination_family_runner import run_case as run_combination
from combination_vertical import run_combination_vertical
from all_products import audit_scenario
from futures_vertical import run_futures_vertical
from linear_vertical import (run_basis_swap_vertical, run_forward_vertical,
                             run_index_swap_vertical, run_swap_vertical)
from linear_family_runner import run_linear_family
from multi_family_fixture import build_cases as multi_cases, broken_case as broken_multi
from multi_family_runner import run_case as run_multi
from multi_vertical import run_multi_vertical
from operational_family_cases import CASES as OPERATIONAL_CASES
from operational_family_runner import run_case as run_operational
from option_vertical import run_option_vertical
from path_family_fixture import build_cases as path_cases, broken_case as broken_path
from path_family_runner import run_case as run_path
from vanilla_family_cases import CASES as VANILLA_CASES, evaluate_case
from vanilla_vertical import run_vanilla_vertical
from simulate import _digest

COMPANY_ID = "HUNAN_YUNENG_SYNTHETIC_TEST_CASE"
GENERATION_ID = "SYN_COMPLETE_GENERATION_001"
COMBINATION_CODES = {"STRADDLE", "STRANGLE", "STRIP", "STRAP",
                     "BUTTERFLY_SPREAD", "BULL_SPREAD", "BEAR_SPREAD"}


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _checked_result(result: dict, expected_status: str, key: str) -> dict:
    if result.get("status") != expected_status:
        raise ValueError(f"{key}: expected {expected_status}, got {result}")
    return result


def build_run_ledger() -> dict:
    matrix = _read_json(ROOT / "docs/d0/commodity-product-matrix.json")
    expected = {f"{p['product_code']}__{structure}"
                for p in matrix["products"] for structure in p["structures"]}
    results: dict[str, dict] = {}

    def add(key: str, scenarios: dict, negative_status: str, oracle_ref: str) -> None:
        if key in results or key not in expected or not scenarios:
            raise ValueError(f"duplicate, unexpected, or empty structure: {key}")
        path = HERE / "全产品输入" / f"{key}.json"
        fixture = _read_json(path)
        raw = fixture["input_bundle"]
        manifest = fixture["manifest"]
        case_context = fixture["risk_case_bundle"]
        if (raw["input_hash"] != _digest(raw) or
                raw["company_id"] != COMPANY_ID or
                raw["generation_id"] != GENERATION_ID or
                raw["case_bundle_id"] != "SYN_COMPLETE_CASE_001" or
                case_context["company_id"] != raw["company_id"] or
                case_context["generation_id"] != raw["generation_id"] or
                case_context["bundle_id"] != raw["case_bundle_id"] or
                manifest["base_fixture_ref"] != "单企业业务基线.json" or
                fixture["enterprise_test_ledger"]["classification"] != "SYNTHETIC_PRIVATE_RECORD" or
                len(raw["exposure_inputs"][0]["business_legs"]) != 2 or
                raw["terms_catalog"][0]["product_code"] != key.split("__", 1)[0] or
                raw["terms_catalog"][0]["feature_ids"] != [key.split("__", 1)[1]]):
            raise ValueError(f"{key}: structural fixture not bound to enterprise baseline")
        if negative_status != "INPUT_REJECTED":
            raise ValueError(f"{key}: negative variant was not rejected")
        audit = audit_scenario(fixture)
        if audit["status"] != "STRUCTURAL_FIXTURE_READY":
            raise ValueError(f"{key}: structural audit failed: {audit['issues']}")
        connected = key in {"COMMODITY_LINEAR__FUTURE",
                            "COMMODITY_LINEAR__FORWARD",
                            "COMMODITY_LINEAR__FIXED_FLOATING_SWAP",
                            "COMMODITY_LINEAR__BASIS_SWAP",
                            "COMMODITY_LINEAR__INDEX_SWAP",
                            "VANILLA_OPTION__EUROPEAN_CALL",
                            "VANILLA_OPTION__EUROPEAN_PUT",
                            "VANILLA_OPTION__AMERICAN_CALL",
                            "VANILLA_OPTION__AMERICAN_PUT",
                            "VANILLA_OPTION__BERMUDAN_CALL",
                            "VANILLA_OPTION__BERMUDAN_PUT"} or key.startswith(
                                "MULTI_UNDERLYING_OPTION__") or key.split("__", 1)[0] in COMBINATION_CODES
        enterprise_vertical = None
        if key == "COMMODITY_LINEAR__FUTURE":
            enterprise_vertical = _checked_result(
                run_futures_vertical(
                    fixture, candidate_term_id=raw["terms_catalog"][0]["term_id"]),
                "TEST_ONLY_CALCULATED", key + ":enterprise_vertical")
            oracle = _read_json(HERE / "单企业期货独立答案.json")
            for scenario_id, expected_scenario in oracle["scenarios"].items():
                actual = enterprise_vertical["scenarios"][scenario_id]
                if (actual["baseline_cny"] != expected_scenario["baseline_cny"] or
                        actual["adopted_cny"] != expected_scenario["adopted_cny"]):
                    raise ValueError("catalog future enterprise result differs from hand oracle")
        elif key == "COMMODITY_LINEAR__FORWARD":
            enterprise_vertical = _checked_result(
                run_forward_vertical(fixture), "TEST_ONLY_CALCULATED",
                key + ":enterprise_vertical")
            oracle = _read_json(HERE / "单企业远期独立答案.json")
            for scenario_id, expected_scenario in oracle["scenarios"].items():
                actual = enterprise_vertical["scenarios"][scenario_id]
                if (actual["baseline_cny"] != expected_scenario["baseline_cny"] or
                        actual["adopted_cny"] != expected_scenario["adopted_cny"]):
                    raise ValueError("catalog forward enterprise result differs from hand oracle")
        elif key == "COMMODITY_LINEAR__FIXED_FLOATING_SWAP":
            enterprise_vertical = _checked_result(
                run_swap_vertical(fixture), "TEST_ONLY_CALCULATED",
                key + ":enterprise_vertical")
            oracle = _read_json(HERE / "单企业固定浮动互换独立答案.json")
            for scenario_id, expected_scenario in oracle["scenarios"].items():
                actual = enterprise_vertical["scenarios"][scenario_id]
                if (actual["baseline_cny"] != expected_scenario["baseline_cny"] or
                        actual["adopted_cny"] != expected_scenario["adopted_cny"]):
                    raise ValueError("catalog fixed-floating swap differs from hand oracle")
        elif key == "COMMODITY_LINEAR__BASIS_SWAP":
            enterprise_vertical = _checked_result(
                run_basis_swap_vertical(fixture), "TEST_ONLY_CALCULATED",
                key + ":enterprise_vertical")
            oracle = _read_json(HERE / "单企业基差互换独立答案.json")
            for scenario_id, expected_scenario in oracle["scenarios"].items():
                actual = enterprise_vertical["scenarios"][scenario_id]
                if (actual["baseline_cny"] != expected_scenario["baseline_cny"] or
                        actual["adopted_cny"] != expected_scenario["adopted_cny"]):
                    raise ValueError("catalog basis swap differs from hand oracle")
        elif key == "COMMODITY_LINEAR__INDEX_SWAP":
            enterprise_vertical = _checked_result(
                run_index_swap_vertical(fixture), "TEST_ONLY_CALCULATED",
                key + ":enterprise_vertical")
            oracle = _read_json(HERE / "单企业指数互换独立答案.json")
            for scenario_id, expected_scenario in oracle["scenarios"].items():
                actual = enterprise_vertical["scenarios"][scenario_id]
                if (actual["baseline_cny"] != expected_scenario["baseline_cny"] or
                        actual["adopted_cny"] != expected_scenario["adopted_cny"]):
                    raise ValueError("catalog index swap differs from hand oracle")
        elif key in {"VANILLA_OPTION__EUROPEAN_CALL",
                     "VANILLA_OPTION__EUROPEAN_PUT"}:
            enterprise_vertical = _checked_result(
                run_option_vertical(fixture), "TEST_ONLY_CALCULATED",
                key + ":enterprise_vertical")
            oracle = _read_json(HERE / "单企业普通期权独立答案.json")
            for scenario_id, expected_scenario in oracle[key.split("__", 1)[1]].items():
                actual = enterprise_vertical["scenarios"][scenario_id]
                if (actual["baseline_cny"] != expected_scenario["baseline_cny"] or
                        actual["adopted_cny"] != expected_scenario["adopted_cny"]):
                    raise ValueError("catalog option enterprise result differs from hand oracle")
        elif key in {"VANILLA_OPTION__AMERICAN_CALL", "VANILLA_OPTION__AMERICAN_PUT",
                     "VANILLA_OPTION__BERMUDAN_CALL", "VANILLA_OPTION__BERMUDAN_PUT"}:
            enterprise_vertical = _checked_result(
                run_vanilla_vertical(fixture), "TEST_ONLY_CALCULATED",
                key + ":enterprise_vertical")
            oracle = _read_json(HERE / "vanilla_vertical_oracle.json")
            expected_case = oracle[key.split("__", 1)[1]]
            for scenario_id, expected_value in expected_case["adopted_cny"].items():
                actual = enterprise_vertical["scenarios"][scenario_id]
                if (not math.isclose(actual["adopted_cny"], expected_value, abs_tol=1e-7) or
                        not math.isclose(actual["option_cashflow_cny"],
                                         expected_case["option_cashflow_cny"][scenario_id], abs_tol=1e-7) or
                        actual["exercise_payment_date"] != expected_case["exercise_payment_date"][scenario_id]):
                    raise ValueError("catalog early exercise option differs from hand oracle")
        elif key.startswith("MULTI_UNDERLYING_OPTION__"):
            enterprise_vertical = _checked_result(
                run_multi_vertical(fixture), "TEST_ONLY_CALCULATED",
                key + ":enterprise_vertical")
            oracle = _read_json(HERE / "单企业多标的独立答案.json")
            expected_case = oracle[key.split("__", 1)[1]]
            if (enterprise_vertical["premium_cny"] != oracle["premium_cny"] or
                    enterprise_vertical["fee_cny"] != oracle["fee_cny"]):
                raise ValueError("catalog multi option costs differ from hand oracle")
            for scenario_id, expected_value in expected_case["adopted_cny"].items():
                actual = enterprise_vertical["scenarios"][scenario_id]
                if (actual["adopted_cny"] != expected_value or
                        actual["option_payoff_cny"] != expected_case["option_payoff_cny"][scenario_id]):
                    raise ValueError("catalog multi option differs from hand oracle")
        elif key.split("__", 1)[0] in COMBINATION_CODES:
            enterprise_vertical = _checked_result(
                run_combination_vertical(fixture), "TEST_ONLY_CALCULATED",
                key + ":enterprise_vertical")
            expected_case = _read_json(HERE / "单企业组合期权独立答案.json")["cases"][key]
            if (enterprise_vertical["premium_cny"] != expected_case["premium_cny"] or
                    enterprise_vertical["fee_cny"] != expected_case["fee_cny"]):
                raise ValueError("catalog combination costs differ from hand oracle")
            for scenario_id, expected_value in expected_case["adopted_cny"].items():
                actual = enterprise_vertical["scenarios"][scenario_id]
                if (actual["adopted_cny"] != expected_value or
                        actual["option_payoff_cny"] != expected_case["payoff_cny"][scenario_id]):
                    raise ValueError("catalog combination differs from hand oracle")
        results[key] = {
            "company_id": COMPANY_ID, "generation_id": GENERATION_ID,
            "structural_input_file": f"全产品输入/{key}.json",
            "structural_input_hash": raw["input_hash"],
            "structural_status": "STRUCTURAL_FIXTURE_READY",
            "positive_status": "TEST_ONLY_CALCULATED",
            "negative_status": negative_status,
            "positive_scenarios": scenarios,
            "oracle_ref": oracle_ref,
            "production_route_status": "PLANNED",
            "input_mapping_status": "TEST_ONLY_CONNECTED" if connected else "NOT_CONNECTED",
            **({"enterprise_vertical": enterprise_vertical} if connected else {}),
        }

    linear = _read_json(HERE / "linear_family_cases.json")
    linear_result = _checked_result(run_linear_family(linear), "TEST_ONLY_CALCULATED", "COMMODITY_LINEAR")
    for structure, scenarios in linear_result["structures"].items():
        bad = copy.deepcopy(linear)
        bad["terms"][structure]["generation_id"] = "OLD_GENERATION"
        rejected = run_linear_family(bad)["status"]
        add(f"COMMODITY_LINEAR__{structure}", scenarios, rejected,
            "linear_family_expected.json")

    for structure in VANILLA_CASES:
        result = evaluate_case(structure)
        if result["route_status"] != "PLANNED":
            raise ValueError("vanilla route unexpectedly enabled")
        try:
            evaluate_case(structure, {"volatility": None})
        except ValueError:
            rejected = "INPUT_REJECTED"
        else:
            rejected = "NOT_REJECTED"
        add(f"VANILLA_OPTION__{structure}", {"BASE": result}, rejected,
            "vanilla_family_test.py")

    for key, case in combination_cases().items():
        result = _checked_result(run_combination(case), "TEST_ONLY_CALCULATED", key)
        rejected = run_combination(broken_combination(case))["status"]
        add(key, {"BASE": result}, rejected, "combination_family_test.py")

    for key, case in path_cases().items():
        scenarios = {name: _checked_result(run_path(case, scenario),
                        "TEST_ONLY_CALCULATED", key + ":" + name)
                     for name, scenario in case["scenarios"].items()}
        rejected = run_path(broken_path(case), case["scenarios"]["after_high"])["status"]
        add(key, scenarios, rejected, "path_family_test.py")

    for key, case in multi_cases().items():
        result = _checked_result(run_multi(case), "TEST_ONLY_CALCULATED", key)
        rejected = run_multi(broken_multi(case))["status"]
        add(key, {"BASE": result}, rejected, "multi_family_test.py")

    operational_missing = {
        "ACCUMULATOR": "adverse_multiplier", "DEACCUMULATOR": "knockout_level",
        "TARGET_REDEMPTION": "target_gain", "SWING": "total_min",
        "FLEXIBLE_DELIVERY": "terminal_quantity", "STORAGE": "loss_per_period",
        "TOLLING": "output_yield",
    }
    for structure, case in OPERATIONAL_CASES.items():
        key = case["manifest"]["product_code"] + "__" + structure
        result = _checked_result(run_operational(case), "TEST_ONLY_PATH_CASHFLOW", key)
        bad = copy.deepcopy(case)
        del bad["terms"][operational_missing[structure]]
        rejected = run_operational(bad)["status"]
        add(key, {"BASE": result}, rejected, "operational_family_test.py")

    if set(results) != expected:
        raise ValueError(f"matrix coverage mismatch: missing={sorted(expected - set(results))}, extra={sorted(set(results) - expected)}")
    connected_count = sum(case["input_mapping_status"] == "TEST_ONLY_CONNECTED"
                          for case in results.values())
    unconnected_keys = sorted(key for key, case in results.items()
                              if case["input_mapping_status"] != "TEST_ONLY_CONNECTED")
    return {
        "classification": "SYNTHETIC_TEST_ONLY",
        "company_id": COMPANY_ID, "generation_id": GENERATION_ID,
        "matrix_version": matrix["matrix_version"],
        "product_codes": len(matrix["products"]), "structures": len(results),
        "positive_scenario_runs": sum(len(case["positive_scenarios"])
                                      for case in results.values()),
        "negative_structures_rejected": sum(case["negative_status"] == "INPUT_REJECTED"
                                            for case in results.values()),
        "input_mapping_connected_structures": connected_count,
        "input_mapping_unconnected_keys": unconnected_keys,
        "scope": "structural fixtures joined by identity to isolated synthetic math vectors",
        "input_mapping_status": f"PARTIAL_TEST_ONLY_{connected_count}_OF_{len(results)}",
        "model_run_status": "NOT_PRODUCED",
        "production_route_status": "PLANNED",
        "cases": dict(sorted(results.items())),
    }


if __name__ == "__main__":
    report = build_run_ledger()
    (HERE / "全产品隔离运行账本.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items()
                      if key not in {"cases", "input_mapping_unconnected_keys"}},
                     ensure_ascii=False))
