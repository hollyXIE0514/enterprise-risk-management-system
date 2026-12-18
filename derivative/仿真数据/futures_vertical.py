"""Isolated test runner for one synthetic company futures hedge.

This exercises real deterministic Derivative primitives but does not
produce an approved ModelRun or production DerivativesBundle.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))

from app.derivative.cashflow_ledger import Cashflow
from app.derivative.exposure_assessment import _affine, assess_affine_exposure
from app.derivative.pricing_futures import FuturesMark, price_futures_marks
from app.derivative.scenario_analysis import Scenario, evaluate_scenarios

from enterprise_case import build_enterprise_case
from simulate import _digest, validation_projection


def _rejected(reason: str) -> dict:
    return {"status": "INPUT_REJECTED", "issues": [reason],
            "classification": "SYNTHETIC_TEST_ONLY"}


def run_futures_vertical(fixture: dict, *,
                         candidate_term_id: str = "SYN_NEW_FUTURE_001") -> dict:
    """Compute one predeclared test-only long-future strategy and its P&L."""
    try:
        if fixture["manifest"]["classification"] != "SYNTHETIC_TEST_ONLY":
            return _rejected("SYNTHETIC_LABEL_REQUIRED")
        raw = fixture["input_bundle"]
        if raw["input_hash"] != _digest(raw):
            return _rejected("INPUT_HASH_MISMATCH")
        case = fixture["risk_case_bundle"]
        if (case["company_id"] != raw["company_id"] or
                case["bundle_id"] != raw["case_bundle_id"] or
                case["generation_id"] != raw["generation_id"]):
            return _rejected("CASE_IDENTITY_MISMATCH")
        scenario_set = fixture["scenario_set"]
        if (scenario_set["classification"] != "SYNTHETIC_TEST_ONLY" or
                scenario_set["generation_id"] != raw["generation_id"] or
                scenario_set["base_input_hash"] != raw["input_hash"] or
                scenario_set.get("input_hash") != _digest(scenario_set) or
                scenario_set["frozen_before_candidate_evaluation"] is not True):
            return _rejected("SCENARIO_VERSION_MISMATCH")
        projected = validation_projection(fixture)
        exposure = assess_affine_exposure(
            projected, reference_id="SYN_FUTURE_PRICE",
            underlying_ref="SYN_FUTURE_001")
        if exposure.status != "DETERMINED":
            return _rejected("EXPOSURE_" + exposure.status + ":" +
                             ",".join(exposure.issues))
        quantity = exposure.residual_purchase_sensitivity
        assert quantity is not None
        bundle = projected
        group = bundle["exposure_inputs"][0]
        terms = {term["term_id"]: term for term in bundle["terms_catalog"]}
        new_term = terms[candidate_term_id]
        old_term = terms["SYN_EXISTING_FUTURE_001"]
        new_quantity = new_term["fields"]["notional_schedule"]["value"]["rows"][0]["quantity"]
        if new_term["product_code"] != "COMMODITY_LINEAR" or new_quantity != quantity:
            return _rejected("NEW_FUTURE_QUANTITY_MISMATCH")
        market = {q["quote_id"]: q["fields"]["price_or_volatility"]["value"]
                  for q in bundle["market_snapshots"][0]["quotes"]}
        entry = new_term["fields"]["futures_entry_price"]["value"]
        if entry != market[new_term["fields"]["mark_schedule"]["value"]["entry_price_ref"]]:
            return _rejected("FUTURE_ENTRY_PRICE_MISMATCH")
        fee_ref = new_term["fields"]["premium_and_fees"]["value"]["fee_quote_ref"]
        fee_per_lot = market[fee_ref]
        inventory = group["fields"]["inventory_records"]["value"]
        ledger = fixture["enterprise_test_ledger"]
        if (ledger["classification"] != "SYNTHETIC_PRIVATE_RECORD" or
                ledger["commodity_id"] != group["commodity_id"] or
                ledger["inventory_consumed_tonnes"] != inventory["quantity"] or
                ledger["inventory_book_cost_cny_per_tonne"] != inventory["book_cost_cny_per_tonne"] or
                ledger["new_future_entry_cny_per_tonne"] != entry or
                ledger["new_future_fee_cny_per_lot"] != fee_per_lot or
                ledger["new_future_lot_tonnes"] != new_term["fields"]["contract_multiplier"]["value"]):
            return _rejected("TEST_LEDGER_MISMATCH")
        inventory_cost = (inventory["quantity"] *
                          inventory["book_cost_cny_per_tonne"])
        protection = group["existing_protections"][0]
        old_qty = protection["remaining_quantity"]["value"]
        old_entry = protection["coverage_rule"]["value"][
            "entry_price_cny_per_tonne"]
        if old_qty != old_term["fields"]["notional_schedule"]["value"]["rows"][0]["quantity"]:
            return _rejected("EXISTING_FUTURE_QUANTITY_MISMATCH")
        if old_entry != old_term["fields"]["futures_entry_price"]["value"]:
            return _rejected("EXISTING_FUTURE_ENTRY_MISMATCH")
        if old_entry != ledger["existing_future_entry_cny_per_tonne"]:
            return _rejected("TEST_LEDGER_MISMATCH")
        lot_tonnes = new_term["fields"]["contract_multiplier"]["value"]
        if quantity < 0 or quantity / lot_tonnes != int(quantity / lot_tonnes):
            return _rejected("TEST_FUTURE_LOT_MISMATCH")
        scenario_rows = scenario_set["scenarios"]
        if any(not isinstance(row.get("future_path_cny_per_tonne"), list) or
               len(row["future_path_cny_per_tonne"]) != 2 or
               row["future_path_cny_per_tonne"][-1] != row["future_cny_per_tonne"] or
               any(type(price) not in (int, float) or price <= 0
                   for price in row["future_path_cny_per_tonne"])
               for row in scenario_rows):
            return _rejected("SCENARIO_PATH_MISMATCH")
        scenario_prices = {item["scenario_id"]: item["future_cny_per_tonne"]
                           for item in scenario_rows}
        if len(scenario_prices) != len(scenario_rows):
            return _rejected("DUPLICATE_SCENARIO_ID")
        refs = market

        def cashflows(factors):
            future = factors["SYN_FUTURE_PRICE"]
            business = []
            for leg in group["business_legs"]:
                fields = leg["fields"]
                qty = fields["quantity_schedule"]["value"]["rows"][0]["quantity"]
                fixed = fields["fixed_price_portion"]["value"]
                formula = fields["price_formula"]["value"]["expression"]
                intercept, slope = _affine(formula, "SYN_FUTURE_PRICE", refs)
                floating_price = intercept + slope * future
                if leg["side"] == "PURCHASE":
                    fixed_price = fields["fixed_purchase_price"]["value"]
                    amount = -(fixed * fixed_price + (qty - fixed) * floating_price)
                else:
                    amount = qty * floating_price
                business.append(Cashflow(
                    leg["leg_id"], leg["leg_id"], date(2030, 7, 2),
                    "CNY", "BUSINESS", amount))
            business.append(Cashflow(
                "SYN_INVENTORY_COST", "SYN_INVENTORY_001", date(2030, 7, 2),
                "CNY", "BUSINESS", -inventory_cost))
            old = price_futures_marks(
                [FuturesMark(0, old_entry, 1), FuturesMark(.5, future, 1)],
                protection["position_side"], old_qty / lot_tonnes, lot_tonnes)
            new = price_futures_marks(
                [FuturesMark(0, entry, 1), FuturesMark(.5, future, 1)],
                "LONG", quantity / lot_tonnes, lot_tonnes)
            business.extend([
                Cashflow("SYN_OLD_FUTURE", protection["term_id"],
                         date(2030, 7, 2), "CNY", "EXISTING_PROTECTION",
                         old.net_present_value),
                Cashflow("SYN_NEW_FUTURE", candidate_term_id,
                         date(2030, 7, 2), "CNY", "NEW_STRATEGY",
                         new.net_present_value),
                Cashflow("SYN_NEW_FEE", "SYN_FEE_PER_LOT",
                         date(2030, 1, 1), "CNY", "FEE",
                         -fee_per_lot * quantity / lot_tonnes),
            ])
            return business

        scenarios = evaluate_scenarios([
            Scenario(row["scenario_id"], row["kind"],
                     {"SYN_FUTURE_PRICE": row["future_cny_per_tonne"]})
            for row in scenario_rows
        ], cashflows)
        return {
            "status": "TEST_ONLY_CALCULATED",
            "classification": "SYNTHETIC_TEST_ONLY",
            "company_id": bundle["company_id"],
            "generation_id": bundle["generation_id"],
            "candidate_term_id": candidate_term_id,
            "residual_tonnes": quantity,
            "scenarios": {item.scenario_id: {
                "future_cny_per_tonne": scenario_prices[item.scenario_id],
                "baseline_cny": item.pnl.baseline_net,
                "adopted_cny": item.pnl.adopted_net,
                "incremental_cny": item.pnl.incremental_change,
            } for item in scenarios},
            "unverified_stages": ["independent_model_route_validation",
                                  "formal_ModelRun", "quantified_DerivativesBundle"],
        }
    except (KeyError, TypeError, ValueError, IndexError, AssertionError) as error:
        return _rejected(type(error).__name__ + ":" + str(error))


def main() -> None:
    fixture = build_enterprise_case()
    result = run_futures_vertical(fixture)
    (HERE / "单企业期货运行结果.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
