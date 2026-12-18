"""Test-only bridge from seven matrix fixtures to locked-path cash-flow cases.

All amounts and paths below are invented.  The bridge proves a reproducible
term-to-path mapping, not an optimal policy or a production valuation model.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from all_products import _matrix, audit_scenario, build_scenario
from enterprise_case import build_enterprise_case
from operational_family_cases import CASES
from operational_family_runner import run_case
from simulate import _digest, _field


HERE = Path(__file__).resolve().parent
INPUT_DIR = HERE / "共享补充数据"
EXPECTED_DIR = HERE / "共享预期答案"
VERSION = "shared-operational-path-v1"
SCALE = 10000  # Invented normalized prices -> CNY/tonne; no observed quote.
PERIODS = ("2030-01-02", "2030-04-01", "2030-07-01")
QUANTITY = {"ACCUMULATOR", "DEACCUMULATOR", "TARGET_REDEMPTION"}

# Independent arithmetic, written as literals rather than obtained from run_case.
# All cash flows are signed CNY for the holder and exclude an upfront premium.
HAND_ORACLE = {
    "ACCUMULATOR": {"quantity": [4, 2, 0], "cashflow_cny": [-40000, 40000, 0],
                    "state": [4, 6, 6], "target_progress_cny": [0, 40000, 40000],
                    "discounted_cashflow_cny": -4000, "terminal_state": "KNOCKED_OUT"},
    "DEACCUMULATOR": {"quantity": [4, 2, 0], "cashflow_cny": [-40000, 40000, 0],
                      "state": [4, 6, 6], "target_progress_cny": [0, 40000, 40000],
                      "discounted_cashflow_cny": -4000, "terminal_state": "KNOCKED_OUT"},
    "TARGET_REDEMPTION": {"quantity": [4, 1.25, 0], "cashflow_cny": [-40000, 50000, 0],
                          "state": [4, 5.25, 5.25],
                          "target_progress_cny": [10000, 60000, 60000],
                          "discounted_cashflow_cny": 5000,
                          "terminal_state": "TARGET_REACHED"},
    "SWING": {"quantity": [1, 0, 2], "cashflow_cny": [-20000, 0, 100000],
              "state": [1, 1, 3], "discounted_cashflow_cny": 60000,
              "terminal_state": "SETTLED"},
    "FLEXIBLE_DELIVERY": {"quantity": [1, 2, 1],
                          "cashflow_cny": [-20000, 40000, 50000],
                          "state": [3, 1, 0], "discounted_cashflow_cny": 56000,
                          "terminal_state": "SETTLED"},
    "STORAGE": {"quantity": [2, -1, -1],
                "cashflow_cny": [-180000, 110000, 140000],
                "state": [2, 1, 0], "discounted_cashflow_cny": 31000,
                "terminal_state": "SETTLED"},
    "TOLLING": {"quantity": [1, 0, 2], "cashflow_cny": [60000, 0, 140000],
                "state": [2, 2, 0], "output_quantity": [0.8, 0, 1.6],
                "discounted_cashflow_cny": 172000,
                "terminal_state": "SETTLED"},
}


NEGATIVE_VARIANTS = {
    "ACCUMULATOR": ("event_order", "replace", "QUANTITY_BEFORE_KNOCKOUT",
                    "quantity event order or seasoned state missing"),
    "DEACCUMULATOR": ("knockout_level", "remove", None, "knockout_level"),
    "TARGET_REDEMPTION": ("prior_gain", "remove", None, "prior_gain"),
    "SWING": ("nomination", "replace", [3, 0, 2],
              "nomination violates period bounds"),
    "FLEXIBLE_DELIVERY": ("terminal_quantity", "remove", None,
                          "terminal_quantity"),
    "STORAGE": ("nomination", "replace", [3, -1, -2],
                "storage rate exceeded"),
    "TOLLING": ("capacity", "replace", [0, 2, 2],
                "tolling nomination exceeds capacity"),
}


def _product(structure: str) -> dict:
    code = ("QUANTITY_OR_TERMINATION_OPTION" if structure in QUANTITY
            else "OPERATIONAL_OPTIONALITY")
    return next(p for p in _matrix()["products"] if p["product_code"] == code)


def _path_case(structure: str) -> dict:
    case = copy.deepcopy(CASES[structure])
    case["terms"]["periods"] = list(PERIODS)
    case["market"]["spot"] = [x * SCALE for x in case["market"]["spot"]]
    for key in ("strike", "knockout_level", "target_gain", "prior_gain",
                "fee_per_unit", "variable_cost"):
        if key in case["terms"] and case["terms"][key] is not None:
            case["terms"][key] *= SCALE
    if "output_price" in case["terms"]:
        case["terms"]["output_price"] = [
            x * SCALE for x in case["terms"]["output_price"]]
    case["manifest"]["path_version"] = VERSION
    case["market"]["source_classification"] = "SYNTHETIC_MARKET"
    return case


def _obligations(structure: str, case: dict) -> list[dict]:
    terms = case["terms"]
    rows = []
    for i, date in enumerate(PERIODS):
        row = {"period": date, "settlement_date": date,
               "unit": "tonne", "holder_signed_cash_unit": "CNY",
               "locked_nominated_quantity": (None if structure in QUANTITY
                                             else terms["nomination"][i]),
               "spot_cny_per_tonne": case["market"]["spot"][i],
               "discount_factor": case["market"]["discount_factors"][i]}
        if structure in QUANTITY:
            row.update({"base_quantity_tonnes": terms["base_quantity"],
                        "adverse_multiplier": terms["adverse_multiplier"],
                        "event_order": terms["event_order"]})
        elif structure in {"SWING", "FLEXIBLE_DELIVERY"}:
            row.update({"period_min_tonnes": terms["period_min"][i],
                        "period_max_tonnes": terms["period_max"][i]})
        elif structure == "STORAGE":
            row.update({"capacity_tonnes": terms["capacity"],
                        "injection_limit_tonnes": terms["injection_limit"],
                        "withdrawal_limit_tonnes": terms["withdrawal_limit"],
                        "handling_fee_cny_per_tonne": terms["fee_per_unit"]})
        else:
            row.update({"period_capacity_tonnes": terms["capacity"][i],
                        "input_inventory_start_tonnes": terms["initial_input_inventory"],
                        "output_price_cny_per_tonne": terms["output_price"][i],
                        "variable_cost_cny_per_tonne": terms["variable_cost"]})
        rows.append(row)
    return rows


def build_supplement(structure: str) -> dict:
    product = _product(structure)
    base = build_scenario(product, structure)
    common = build_enterprise_case()
    case = _path_case(structure)
    bundle = base["input_bundle"]
    assert bundle["company_id"] == common["input_bundle"]["company_id"]
    assert bundle["generation_id"] == common["input_bundle"]["generation_id"]
    assert case["manifest"]["company_id"] == bundle["company_id"]
    assert case["manifest"]["generation_id"] == bundle["generation_id"]
    term = bundle["terms_catalog"][0]
    rows = _obligations(structure, case)
    patch = {
        "test_locked_path_terms": _field(case["terms"], "OBJECT"),
        "test_locked_path_market": _field(case["market"], "OBJECT"),
        "test_period_obligations": _field(rows, "ARRAY"),
    }
    negative_key, negative_action, negative_value, negative_issue = NEGATIVE_VARIANTS[structure]
    if structure in QUANTITY:
        patch["periodic_quantity"] = _field(
            {"dates": list(PERIODS), "base_tonnes_per_date": case["terms"]["base_quantity"],
             "adverse_multiplier": case["terms"]["adverse_multiplier"]}, "OBJECT")
        patch["quantity_multiplier"] = _field(case["terms"]["adverse_multiplier"], "NUMBER")
        patch["knockout_rule"] = _field(
            {"level_cny_per_tonne": case["terms"]["knockout_level"],
             "event_order": case["terms"]["event_order"]}, "OBJECT")
        patch["target_rule"] = _field(
            {"target_gain_cny": case["terms"]["target_gain"],
             "prior_gain_cny": case["terms"]["prior_gain"],
             "prior_terminated": case["terms"]["prior_terminated"]}, "OBJECT")
    else:
        patch["nomination_schedule"] = _field(
            {"dates": list(PERIODS), "quantity_tonnes": case["terms"]["nomination"],
             "locked": True}, "OBJECT")
        if structure in {"SWING", "FLEXIBLE_DELIVERY"}:
            patch["daily_and_total_volume_bounds"] = _field({
                "period_min_tonnes": case["terms"]["period_min"],
                "period_max_tonnes": case["terms"]["period_max"],
                "total_min_tonnes": case["terms"].get("total_min"),
                "total_max_tonnes": case["terms"].get("total_max"),
                "prior_used_tonnes": case["terms"].get("prior_used")}, "OBJECT")
        if structure == "STORAGE":
            patch["operational_constraints"] = _field({
                "inventory_capacity_tonnes": case["terms"]["capacity"],
                "injection_limit_tonnes": case["terms"]["injection_limit"],
                "withdrawal_limit_tonnes": case["terms"]["withdrawal_limit"],
                "loss_fraction_per_period": case["terms"]["loss_per_period"],
                "initial_inventory_tonnes": case["terms"]["initial_inventory"]}, "OBJECT")
        if structure == "TOLLING":
            patch["operational_constraints"] = _field({
                "capacity_tonnes_by_period": case["terms"]["capacity"],
                "input_inventory_tonnes": case["terms"]["initial_input_inventory"],
                "input_per_unit": case["terms"]["input_per_unit"],
                "output_yield": case["terms"]["output_yield"]}, "OBJECT")
        patch["terminal_obligation"] = _field({
            "date": PERIODS[-1],
            "terminal_inventory_tonnes": case["terms"].get("terminal_inventory"),
            "terminal_input_inventory_tonnes": case["terms"].get("terminal_input_inventory"),
            "terminal_delivery_tonnes": case["terms"].get("terminal_quantity")}, "OBJECT")
    return {
        "classification": "SYNTHETIC_TEST_ONLY",
        "company_id": bundle["company_id"],
        "generation_id": bundle["generation_id"],
        "product_code": product["product_code"], "structure": structure,
        "base_input_hash": bundle["input_hash"],
        "scenario_set_id": base["scenario_set"]["scenario_set_id"],
        "version": VERSION, "source_refs": [
            {"path": "仿真数据/all_products.py", "function": "build_scenario",
             "generator_version": base["manifest"]["generator_version"]},
            {"path": "仿真数据/enterprise_case.py", "function": "build_enterprise_case",
             "base_input_hash": common["input_bundle"]["input_hash"]},
            {"path": "仿真数据/operational_family_cases.py", "kind": "invented_locked_path"}],
        "permission": "TEST_ONLY_NO_ENTERPRISE_INFERENCE",
        "term_id": term["term_id"], "term_version": "SYNTHETIC_PATH_1",
        "period_obligations": rows, "term_field_overrides": patch,
        "negative_variants": [{
            "variant_id": f"{structure}_REJECT_REQUIRED_STATE_OR_LIMIT",
            "field_path": ["term_field_overrides", "test_locked_path_terms",
                           "value", negative_key],
            "action": negative_action, "value": negative_value,
            "expected_status": "INPUT_REJECTED",
            "expected_stop_point": "operational_family_runner.run_case",
            "expected_issue_contains": negative_issue,
        }],
        "model_catalog_status": "PLANNED",
        "valuation_status": "PATH_CASHFLOW_ONLY",
        "limitations": ["NO_OPTIMAL_NOMINATION_POLICY", "NO_FAIR_VALUE_MODEL",
                        "NO_ENTERPRISE_PNL_OR_MODEL_RUN", "NOT_REAL_COMPANY_OR_MARKET_DATA"],
    }


def apply_negative_variant(supplement: dict, variant: dict) -> dict:
    """Apply one declared test mutation to an independent copy."""
    bad = copy.deepcopy(supplement)
    path = variant["field_path"]
    target = bad
    for part in path[:-1]:
        target = target[part]
    if variant["action"] == "remove":
        target.pop(path[-1])
    elif variant["action"] == "replace":
        target[path[-1]] = copy.deepcopy(variant["value"])
    else:
        raise ValueError("unknown negative action")
    return bad


def replay_supplement(supplement: dict) -> dict:
    """Rebuild and bind the exact matrix fixture before isolated path replay."""
    product = _product(supplement["structure"])
    base = build_scenario(product, supplement["structure"])
    bundle = base["input_bundle"]
    if (supplement["classification"] != "SYNTHETIC_TEST_ONLY" or
            supplement["permission"] != "TEST_ONLY_NO_ENTERPRISE_INFERENCE" or
            supplement["version"] != VERSION or
            supplement["product_code"] != product["product_code"] or
            supplement["company_id"] != bundle["company_id"] or
            supplement["generation_id"] != bundle["generation_id"] or
            supplement["base_input_hash"] != bundle["input_hash"] or
            supplement["scenario_set_id"] != base["scenario_set"]["scenario_set_id"] or
            supplement["model_catalog_status"] != "PLANNED" or
            supplement["valuation_status"] != "PATH_CASHFLOW_ONLY" or
            supplement["term_version"] != "SYNTHETIC_PATH_1"):
        raise ValueError("baseline identity, version or test permission mismatch")
    term = bundle["terms_catalog"][0]
    if supplement["term_id"] != term["term_id"]:
        raise ValueError("term identity mismatch")
    term["fields"].update(copy.deepcopy(supplement["term_field_overrides"]))
    term["term_version"] = supplement["term_version"]
    bundle["input_hash"] = _digest(bundle)
    base["scenario_set"]["base_input_hash"] = bundle["input_hash"]
    base["scenario_set"]["input_hash"] = _digest(base["scenario_set"])
    audited = audit_scenario(base)
    if audited["status"] != "STRUCTURAL_FIXTURE_READY":
        raise ValueError(f"matrix fixture failed: {audited['issues']}")
    fields = term["fields"]
    case = {"manifest": copy.deepcopy(CASES[supplement["structure"]]["manifest"]),
            "terms": fields["test_locked_path_terms"]["value"],
            "market": fields["test_locked_path_market"]["value"]}
    case["manifest"]["path_version"] = VERSION
    if fields["test_period_obligations"]["value"] != supplement["period_obligations"]:
        raise ValueError("period obligation mapping mismatch")
    result = run_case(case)
    if result["status"] != "TEST_ONLY_PATH_CASHFLOW":
        raise ValueError(f"path rejected: {result.get('issues')}")
    return result


def build_expected(structure: str, supplement: dict) -> dict:
    answer = HAND_ORACLE[structure]
    state_key = ("cumulative_quantity" if structure in QUANTITY else
                 "used_rights" if structure == "SWING" else
                 "input_inventory" if structure == "TOLLING" else "inventory")
    periods = []
    for i, date in enumerate(PERIODS):
        item = {"period": date, "quantity_tonnes": answer["quantity"][i],
                "cashflow_cny": answer["cashflow_cny"][i],
                "discount_factor": [1, 0.9, 0.8][i],
                "discounted_cashflow_cny": answer["cashflow_cny"][i] * [1, 0.9, 0.8][i],
                state_key: answer["state"][i]}
        if structure in QUANTITY:
            item["target_progress_cny"] = answer["target_progress_cny"][i]
        if structure == "TOLLING":
            item["output_quantity_tonnes"] = answer["output_quantity"][i]
        periods.append(item)
    return {key: supplement[key] for key in (
        "classification", "company_id", "generation_id", "product_code",
        "structure", "base_input_hash", "scenario_set_id", "version")} | {
        "oracle_method": "INDEPENDENT_LITERAL_HAND_ARITHMETIC",
        "scenario_id": "LOCKED_THREE_PERIOD_TEST_PATH",
        "scenario_cashflow": periods,
        "discounted_cashflow_cny": answer["discounted_cashflow_cny"],
        "terminal_state": answer["terminal_state"],
        "valuation_status": "PATH_CASHFLOW_ONLY",
        "model_catalog_status": "PLANNED",
        "meaning": "Conditional cash flow on an invented locked path; no time-zero fair value or optimal decision policy",
    }


def main() -> None:
    INPUT_DIR.mkdir(exist_ok=True)
    EXPECTED_DIR.mkdir(exist_ok=True)
    for structure in HAND_ORACLE:
        supplement = build_supplement(structure)
        expected = build_expected(structure, supplement)
        result = replay_supplement(supplement)
        assert [p["cashflow"] for p in result["periods"]] == [
            p["cashflow_cny"] for p in expected["scenario_cashflow"]]
        assert abs(result["discounted_cashflow"] - expected["discounted_cashflow_cny"]) < 1e-8
        name = f"{supplement['product_code']}__{structure}.json"
        (INPUT_DIR / name).write_text(json.dumps(supplement, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (EXPECTED_DIR / name).write_text(json.dumps(expected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
