"""Single-company synthetic private ledger with separately sourced public context."""

from __future__ import annotations

import copy
import json
from datetime import date, timedelta
from pathlib import Path

from complete_fixture import build_complete_fixture
from simulate import _digest, _field, _not_applicable, _schedule

HERE = Path(__file__).resolve().parent
COMPANY_ID = "HUNAN_YUNENG_SYNTHETIC_TEST_CASE"
FUTURE_REF = "SYN_FUTURE_PRICE"


def _daily_future_path(april_price: float, july_price: float) -> list[dict]:
    """Explicit synthetic Mon-Fri observations anchored at Jan, Apr and Jul."""
    start, middle, end = date(2030, 1, 2), date(2030, 4, 1), date(2030, 7, 1)
    current = start
    observations = []
    while current <= end:
        if current.weekday() < 5:
            left_date, right_date, left_price, right_price = (
                (start, middle, 100000, april_price) if current <= middle else
                (middle, end, april_price, july_price))
            fraction = (current - left_date).days / (right_date - left_date).days
            observations.append({
                "date": current.isoformat(),
                "future_cny_per_tonne": round(
                    left_price + fraction * (right_price - left_price), 6),
            })
        current += timedelta(days=1)
    return observations


def _sale_formula() -> dict:
    unit = "CNY/tonne"
    def node(op, **values):
        return {"op": op, "unit": unit, "currency": "CNY", **values}
    return {
        "expression_kind": "AFFINE_REFERENCE_PRICE",
        "expression": node("ADD", args=[
            node("CONSTANT", value=80000),
            node("MULTIPLY", args=[{"op": "CONSTANT", "value": 0.4,
                                    "unit": "fraction", "currency": None},
                                     node("MARKET_REF", ref_id=FUTURE_REF)]),
        ]),
        "result_unit": unit, "result_currency": "CNY",
        "rounding_rule": "NONE",
    }


def _future_term(template: dict, term_id: str, quantity: int) -> dict:
    term = copy.deepcopy(template)
    term["term_id"] = term_id
    term["product_code"] = "COMMODITY_LINEAR"
    fields = term["fields"]
    fields["notional_schedule"] = _field(_schedule(quantity), "OBJECT", "tonne")
    fields["futures_entry_price"] = _field(100000, "NUMBER", "CNY/tonne", "CNY")
    fields["mark_schedule"] = _field({
        "dates": ["2030-01-01", "2030-07-01"],
        "entry_price_ref": FUTURE_REF,
        "final_price_ref": FUTURE_REF,
        "mark_currency": "CNY", "price_unit": "CNY/tonne",
    }, "OBJECT")
    fields["payoff_definition"] = _field({
        "expression_kind": "LINEAR_FUTURES_VARIATION",
        "expression": {
            "op": "SUBTRACT", "unit": "CNY/tonne", "currency": "CNY",
            "args": [
                {"op": "MARKET_REF", "ref_id": FUTURE_REF,
                 "unit": "CNY/tonne", "currency": "CNY"},
                {"op": "CONSTANT", "value": 100000,
                 "unit": "CNY/tonne", "currency": "CNY"},
            ],
        },
        "result_unit": "CNY/tonne", "result_currency": "CNY",
        "rounding_rule": "NONE",
    }, "OBJECT", "CNY/tonne", "CNY")
    fields["exercise_rule"] = _not_applicable()
    fields["option_type"] = _not_applicable()
    fields["strike"] = _not_applicable()
    fields["premium_and_fees"] = _field({
        "premium": 0, "fee_quote_ref": "SYN_FEE_PER_LOT",
        "test_only": True,
    }, "OBJECT")
    fields["margin_or_collateral_rule"] = _field({
        "margin_quote_ref": "SYN_MARGIN_RATE", "test_only": True,
    }, "OBJECT")
    term["events"] = [
        {"event_id": term_id + "_FIXING", "event_type": "FIXING", "sequence": 1,
         "depends_on_event_ids": [], "schedule_ref": "observation_schedule",
         "rule_ref": "fixing_rule"},
        {"event_id": term_id + "_VARIATION", "event_type": "PAYOFF", "sequence": 2,
         "depends_on_event_ids": [term_id + "_FIXING"],
         "schedule_ref": "payment_schedule", "rule_ref": "payoff_definition"},
    ]
    return term


def build_enterprise_case() -> dict:
    fixture = build_complete_fixture()
    bundle = fixture["input_bundle"]
    case = fixture["risk_case_bundle"]
    fixture["manifest"].update({
        "scenario_id": "HUNAN_YUNENG_SINGLE_COMPANY_SYNTHETIC_LEDGER",
        "generator_version": "4", "scope": "enterprise_baseline_futures_vertical_slice",
    })
    fixture["public_background"] = {
        "company_name": "湖南裕能新能源电池材料股份有限公司",
        "classification": "PUBLIC_COMPANY_FACT",
        "facts": [
            {"fact": "磷酸盐正极材料业务", "source": "https://www.hunanyuneng.com/"},
            {"fact": "2025 年报披露碳酸锂采购和预期销售的期货套保关系",
             "source": "https://static.cninfo.com.cn/finalpage/2026-04-23/1225155057.PDF",
             "location": "第十三节：套期"},
        ],
        "numeric_company_records_used": False,
    }
    fixture["enterprise_test_ledger"] = {
        "classification": "SYNTHETIC_PRIVATE_RECORD",
        "not_actual_company_records": True,
        "commodity_id": "SYNTHETIC_COMMODITY_001",
        "period": "2030-01-01/2030-07-02",
        "inventory_consumed_tonnes": 10,
        "inventory_book_cost_cny_per_tonne": 100000,
        "sale_base_revenue_cny_per_tonne": 120000,
        "existing_future_entry_cny_per_tonne": 100000,
        "new_future_entry_cny_per_tonne": 100000,
        "new_future_fee_cny_per_lot": 5,
        "new_future_lot_tonnes": 1,
        "model_scope": "synthetic commodity-related cash flows only",
    }
    bundle["company_id"] = COMPANY_ID
    case["company_id"] = COMPANY_ID
    bundle["contracting_contexts"][0]["fields"]["signing_entity"] = _field(
        COMPANY_ID, "STRING")
    case["company_profile"]["legal_name"] = fixture["public_background"]["company_name"]
    case["company_profile"]["identity_status"] = "PUBLIC_BACKGROUND_TEST_CONTEXT"
    fixture["risk_case_context"]["company_id"] = COMPANY_ID
    bundle["source_refs"][0]["location"] = "仿真数据/enterprise_case.py"
    bundle["source_refs"][0]["version"] = "4"
    exposure = bundle["exposure_inputs"][0]
    purchase = exposure["business_legs"][0]
    purchase["fields"]["quantity_schedule"] = _field(
        _schedule(90), "OBJECT", "tonne")
    purchase["fields"]["fixed_price_portion"] = _field(
        20, "NUMBER", "tonne")
    purchase["fields"]["price_formula"] = _field({
        "expression_kind": "REFERENCE",
        "expression": {"op": "MARKET_REF", "ref_id": FUTURE_REF,
                       "unit": "CNY/tonne", "currency": "CNY"},
        "result_unit": "CNY/tonne", "result_currency": "CNY",
        "rounding_rule": "NONE",
    }, "OBJECT", "CNY/tonne", "CNY")
    sale = copy.deepcopy(purchase)
    sale["leg_id"] = "SYN_SALE_001"
    sale["side"] = "SALE"
    sale["fields"]["quantity_schedule"] = _field(
        _schedule(50), "OBJECT", "tonne")
    sale["fields"]["fixed_price_portion"] = _field(0, "NUMBER", "tonne")
    sale["fields"]["price_formula"] = _field(
        _sale_formula(), "OBJECT", "CNY/tonne", "CNY")
    sale["fields"]["price_pass_through_rule"] = _field(
        {"coefficient_to_future_price": 0.4,
         "test_only": True}, "OBJECT")
    sale["fields"].pop("fixed_purchase_price", None)
    exposure["business_legs"].append(sale)
    exposure["fields"]["inventory_records"] = _field({
        "as_of": bundle["as_of"], "quantity": 10, "unit": "tonne",
        "allocated_to_requirement_tonnes": 10, "book_cost_cny_per_tonne": 100000,
        "remaining_obligation": 0, "settled_flows": [],
    }, "OBJECT")
    existing_term = _future_term(bundle["terms_catalog"][0],
                                 "SYN_EXISTING_FUTURE_001", 10)
    new_term = _future_term(bundle["terms_catalog"][0],
                            "SYN_NEW_FUTURE_001", 40)
    existing_term["fields"]["premium_and_fees"] = _field({
        "premium": 0, "fees_already_paid": 0, "test_only": True}, "OBJECT")
    bundle["terms_catalog"].extend([existing_term, new_term])
    exposure["existing_protections"] = [{
        "term_id": existing_term["term_id"], "position_side": "LONG",
        "remaining_quantity": _field(10, "NUMBER", "tonne"),
        "covered_leg_ids": [purchase["leg_id"]],
        "coverage_rule": _field({
            "underlying_ref": "SYN_FUTURE_001", "price_delta_per_tonne": 1,
            "entry_price_cny_per_tonne": 100000,
        }, "OBJECT"),
    }]
    bundle["reference_ids"] = sorted(set(bundle["reference_ids"]) |
                                     {existing_term["term_id"], new_term["term_id"]})
    bundle["input_hash"] = _digest(bundle)
    fixture["scenario_set"] = {
        "classification": "SYNTHETIC_TEST_ONLY",
        "scenario_set_id": "SYN_COMPANY_FUTURES_BASE_UP_DOWN_V1",
        "generation_id": bundle["generation_id"],
        "base_input_hash": bundle["input_hash"],
        "frozen_before_candidate_evaluation": True,
        "scenarios": [
            {"scenario_id": "BASE", "kind": "BASE", "future_cny_per_tonne": 100000,
             "future_path_cny_per_tonne": [100000, 100000],
             "second_future_path_cny_per_tonne": [98000, 98000],
             "basis_path_cny_per_tonne": [1000, 1000]},
            {"scenario_id": "UP", "kind": "STRESS", "future_cny_per_tonne": 120000,
             "future_path_cny_per_tonne": [110000, 120000],
             "second_future_path_cny_per_tonne": [100000, 102000],
             "basis_path_cny_per_tonne": [1500, 2000]},
            {"scenario_id": "DOWN", "kind": "STRESS", "future_cny_per_tonne": 80000,
             "future_path_cny_per_tonne": [90000, 80000],
             "second_future_path_cny_per_tonne": [96000, 94000],
             "basis_path_cny_per_tonne": [500, 0]},
        ],
    }
    for scenario in fixture["scenario_set"]["scenarios"]:
        april, july = scenario["future_path_cny_per_tonne"]
        scenario["exercise_price_path"] = _daily_future_path(april, july)
    fixture["scenario_set"]["input_hash"] = _digest(fixture["scenario_set"])
    return fixture


def main() -> None:
    fixture = build_enterprise_case()
    (HERE / "单企业业务基线.json").write_text(
        json.dumps(fixture, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
