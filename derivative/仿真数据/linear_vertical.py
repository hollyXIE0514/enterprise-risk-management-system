"""Test-only forward bridge from matrix terms to enterprise cash-flow scenario."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from app.derivative.pricing_linear import LinearPeriod, price_forward_settlement, price_linear_periods
from futures_vertical import run_futures_vertical


def _claim(fields: dict, name: str):
    claim = fields[name]
    if claim["field_status"] in {"UNKNOWN", "NOT_APPLICABLE"} or claim["value"] is None:
        raise ValueError(name + " missing")
    return claim["value"]


def _number(value: object, name: str, *, positive: bool = False) -> float:
    if (type(value) not in (int, float) or not math.isfinite(value) or
            positive and value <= 0):
        raise ValueError(name + " invalid")
    return float(value)


def _rejected(reason: str) -> dict:
    return {"status": "INPUT_REJECTED", "classification": "SYNTHETIC_TEST_ONLY",
            "issues": [reason]}


def run_forward_vertical(fixture: dict) -> dict:
    try:
        baseline = run_futures_vertical(fixture)
        if baseline["status"] != "TEST_ONLY_CALCULATED":
            return _rejected("BASELINE_" + ",".join(baseline["issues"]))
        raw = fixture["input_bundle"]
        term = raw["terms_catalog"][0]
        fields = term["fields"]
        if (term["product_code"] != "COMMODITY_LINEAR" or
                term["feature_ids"] != ["FORWARD"] or
                term["venue_type"] != "OTC" or
                _claim(fields, "linear_structure") != "FORWARD" or
                _claim(fields, "fixing_schedule")["dates"] != ["2030-07-01"] or
                _claim(fields, "delivery_schedule")["dates"] != ["2030-07-01"] or
                _claim(fields, "payment_schedule")["dates"] != ["2030-07-02"]):
            return _rejected("FORWARD_TERM_MISMATCH")
        context = next(c for c in raw["contracting_contexts"]
                       if c["context_id"] == term["contracting_context_ref"])
        if context["venue_type"] != "OTC" or not context["counterparty_id"]:
            return _rejected("FORWARD_COUNTERPARTY_MISSING")
        quantity = _number(_claim(fields, "notional_schedule")["rows"][0]["quantity"],
                           "quantity", positive=True)
        if quantity != baseline["residual_tonnes"]:
            return _rejected("FORWARD_QUANTITY_MISMATCH")
        multiplier = _number(_claim(fields, "contract_multiplier"),
                             "contract multiplier", positive=True)
        lots = quantity / multiplier
        if lots != int(lots):
            return _rejected("FORWARD_LOT_MISMATCH")
        price_index = _claim(fields, "price_index")
        fixed_price = _number(_claim(fields, "payment_schedule")["fixed_price"],
                              "fixed price", positive=True)
        payoff = _claim(fields, "payoff_definition")["expression"]
        if (payoff["op"] != "SUBTRACT" or
                payoff["args"][0]["ref_id"] != price_index["ref"] or
                payoff["args"][1]["value"] != fixed_price):
            return _rejected("FORWARD_PAYOFF_MISMATCH")
        quote_by_id = {q["quote_id"]: q for q in raw["market_snapshots"][0]["quotes"]}
        forward_quote = quote_by_id[price_index["ref"]]
        if (_claim(forward_quote["fields"], "quote_unit") != "CNY/tonne" or
                _claim(forward_quote["fields"], "quote_currency") != "CNY"):
            return _rejected("FORWARD_QUOTE_UNIT_MISMATCH")
        forward = _number(_claim(forward_quote["fields"], "price_or_volatility"),
                          "forward price", positive=True)
        discount = _number(_claim(quote_by_id["SYN_DISCOUNT_FACTOR"]["fields"],
                                  "price_or_volatility"), "discount", positive=True)
        if discount > 1:
            return _rejected("FORWARD_DISCOUNT_INVALID")
        credit_per_tonne = _number(_claim(fields, "credit_charge_per_tonne"),
                                   "credit charge")
        if credit_per_tonne < 0:
            return _rejected("FORWARD_CREDIT_CHARGE_INVALID")
        fees = _claim(fields, "premium_and_fees")
        if fees["premium"] != 0:
            return _rejected("FORWARD_PREMIUM_INVALID")
        fee_per_lot = _number(_claim(quote_by_id[fees["fee_quote_ref"]]["fields"],
                                     "price_or_volatility"), "fee")
        if fee_per_lot < 0:
            return _rejected("FORWARD_FEE_INVALID")
        priced = price_forward_settlement(
            forward, fixed_price, lots, multiplier, discount, 0.5, "LONG")
        credit = credit_per_tonne * quantity
        fee = fee_per_lot * lots
        scenarios = {}
        for name, result in baseline["scenarios"].items():
            terminal = result["future_cny_per_tonne"]
            strategy_cash = quantity * (terminal - fixed_price)
            scenarios[name] = {
                "future_cny_per_tonne": terminal,
                "baseline_cny": result["baseline_cny"],
                "strategy_cashflow_cny": strategy_cash,
                "adopted_cny": result["baseline_cny"] + strategy_cash - credit - fee,
            }
        return {
            "status": "TEST_ONLY_CALCULATED",
            "classification": "SYNTHETIC_TEST_ONLY",
            "company_id": raw["company_id"], "generation_id": raw["generation_id"],
            "forward_term_id": term["term_id"], "residual_tonnes": quantity,
            "theoretical_present_value_cny": priced.present_value,
            "credit_charge_cny": credit, "fee_cny": fee,
            "scenarios": scenarios,
            "unverified_stages": ["production_model_route", "formal_ModelRun",
                                  "quantified_DerivativesBundle"],
        }
    except (KeyError, TypeError, ValueError, StopIteration, IndexError) as error:
        return _rejected(type(error).__name__ + ":" + str(error))


def run_swap_vertical(fixture: dict, *, structure: str = "FIXED_FLOATING_SWAP") -> dict:
    """Value and replay the explicit two-period fixed/floating matrix swap."""
    try:
        if structure not in {"FIXED_FLOATING_SWAP", "BASIS_SWAP", "INDEX_SWAP"}:
            return _rejected("UNSUPPORTED_SWAP_STRUCTURE")
        baseline = run_futures_vertical(fixture)
        if baseline["status"] != "TEST_ONLY_CALCULATED":
            return _rejected("BASELINE_" + ",".join(baseline["issues"]))
        raw = fixture["input_bundle"]
        term = raw["terms_catalog"][0]
        fields = term["fields"]
        if (term["product_code"] != "COMMODITY_LINEAR" or
                term["feature_ids"] != [structure] or
                term["venue_type"] != "OTC" or
                _claim(fields, "linear_structure") != structure or
                _claim(fields, "position_side") != "RECEIVE_FIRST"):
            return _rejected("SWAP_TERM_MISMATCH")
        context = next(c for c in raw["contracting_contexts"]
                       if c["context_id"] == term["contracting_context_ref"])
        if context["venue_type"] != "OTC" or not context["counterparty_id"]:
            return _rejected("SWAP_COUNTERPARTY_MISSING")
        schedule = _claim(fields, "notional_schedule")
        rows = schedule["rows"]
        quantities = [_number(row["quantity"], "period quantity", positive=True)
                      for row in rows]
        if len(quantities) != 2 or sum(quantities) != baseline["residual_tonnes"]:
            return _rejected("SWAP_QUANTITY_MISMATCH")
        price_refs = _claim(fields, "period_price_refs")
        discount_refs = _claim(fields, "period_discount_refs")
        if (len(price_refs) != 2 or len(discount_refs) != 2 or
                _claim(fields, "fixing_schedule")["dates"] != ["2030-04-01", "2030-07-01"] or
                _claim(fields, "payment_schedule")["dates"] != ["2030-04-02", "2030-07-02"]):
            return _rejected("SWAP_PERIOD_MAPPING_MISMATCH")
        fixing_dates = _claim(fields, "fixing_schedule")["dates"]
        if (rows[0]["period_start"] != "2030-01-01" or
                [row["period_end"] for row in rows] != fixing_dates or
                rows[1]["period_start"] != rows[0]["period_end"] or
                any(row["unit"] != "tonne" for row in rows)):
            return _rejected("SWAP_NOTIONAL_SCHEDULE_MISMATCH")
        fixed = _number(_claim(fields, "payment_schedule")["fixed_price"],
                        "fixed price", positive=True)
        expression = _claim(fields, "payoff_definition")["expression"]
        expected_index_ref = ("SYN_BASIS_PRICE" if structure == "BASIS_SWAP" else
                              "SYN_INDEX_T2" if structure == "INDEX_SWAP" else
                              "SYN_FUTURE_PRICE")
        if (expression["op"] != "SUBTRACT" or
                expression["args"][0]["ref_id"] != expected_index_ref or
                expression["args"][1]["value"] != fixed):
            return _rejected("SWAP_PAYOFF_MISMATCH")
        if price_refs[-1] != expected_index_ref:
            return _rejected("SWAP_INDEX_REF_MISMATCH")
        multiplier = _number(_claim(fields, "contract_multiplier"),
                             "contract multiplier", positive=True)
        quotes = {q["quote_id"]: q for q in raw["market_snapshots"][0]["quotes"]}
        if len(quotes) != len(raw["market_snapshots"][0]["quotes"]):
            return _rejected("DUPLICATE_QUOTE_ID")
        forwards = []
        discounts = []
        for price_ref, discount_ref in zip(price_refs, discount_refs):
            quote = quotes[price_ref]["fields"]
            if (_claim(quote, "quote_unit") != "CNY/tonne" or
                    _claim(quote, "quote_currency") != "CNY"):
                return _rejected("SWAP_PRICE_UNIT_MISMATCH")
            forwards.append(_number(_claim(quote, "price_or_volatility"),
                                    "forward", positive=True))
            discount_quote = quotes[discount_ref]["fields"]
            if (_claim(discount_quote, "quote_unit") != "fraction" or
                    _claim(discount_quote, "quote_currency") != "CNY"):
                return _rejected("SWAP_DISCOUNT_UNIT_MISMATCH")
            df = _number(_claim(discount_quote, "price_or_volatility"),
                         "discount", positive=True)
            if df > 1:
                return _rejected("SWAP_DISCOUNT_INVALID")
            discounts.append(df)
        index_weights = None
        if structure == "INDEX_SWAP":
            definition = _claim(fields, "index_definition")
            if (definition["fixing_rule"] != "SAME_DATE_WEIGHTED_SUM" or
                    len(definition["weights"]) != 2 or
                    len(definition["period_component_refs"]) != 2 or
                    _claim(fields, "price_index")["ref"] != expected_index_ref):
                return _rejected("INDEX_DEFINITION_INVALID")
            index_weights = [_number(w, "index weight") for w in definition["weights"]]
            if min(index_weights) < 0 or not math.isclose(sum(index_weights), 1):
                return _rejected("INDEX_WEIGHTS_INVALID")
            for aggregate, refs in zip(forwards, definition["period_component_refs"]):
                if len(refs) != 2:
                    return _rejected("INDEX_COMPONENT_COUNT_INVALID")
                component_prices = []
                for ref in refs:
                    quote = quotes[ref]["fields"]
                    if (_claim(quote, "quote_unit") != "CNY/tonne" or
                            _claim(quote, "quote_currency") != "CNY"):
                        return _rejected("INDEX_COMPONENT_UNIT_MISMATCH")
                    component_prices.append(_number(
                        _claim(quote, "price_or_volatility"),
                        "index component", positive=True))
                if not math.isclose(aggregate, math.fsum(
                        w * p for w, p in zip(index_weights, component_prices))):
                    return _rejected("INDEX_AGGREGATE_QUOTE_MISMATCH")
        priced = price_linear_periods([
            LinearPeriod(t, forward, fixed, qty / multiplier, multiplier, df)
            for t, forward, qty, df in zip((.25, .5), forwards, quantities, discounts)
        ], "RECEIVE_FIRST")
        credit_per_tonne = _number(_claim(fields, "credit_charge_per_tonne"),
                                   "credit charge")
        if credit_per_tonne < 0:
            return _rejected("SWAP_CREDIT_INVALID")
        fee_terms = _claim(fields, "premium_and_fees")
        if fee_terms["premium"] != 0:
            return _rejected("SWAP_PREMIUM_INVALID")
        fee_quote = quotes[fee_terms["fee_quote_ref"]]["fields"]
        if (_claim(fee_quote, "quote_unit") != "CNY/lot" or
                _claim(fee_quote, "quote_currency") != "CNY"):
            return _rejected("SWAP_FEE_UNIT_MISMATCH")
        fee_per_lot = _number(_claim(fee_quote, "price_or_volatility"), "fee")
        if fee_per_lot < 0:
            return _rejected("SWAP_FEE_INVALID")
        credit = sum(quantities) * credit_per_tonne
        fee = sum(quantities) / multiplier * fee_per_lot
        scenarios = {}
        if structure == "INDEX_SWAP":
            paths = {row["scenario_id"]: [
                math.fsum((index_weights[0] * primary,
                           index_weights[1] * secondary))
                for primary, secondary in zip(
                    row["future_path_cny_per_tonne"],
                    row["second_future_path_cny_per_tonne"])]
                for row in fixture["scenario_set"]["scenarios"]}
            if any(len(row["second_future_path_cny_per_tonne"]) != 2
                   for row in fixture["scenario_set"]["scenarios"]):
                return _rejected("INDEX_SCENARIO_PERIOD_MISMATCH")
        else:
            path_field = ("basis_path_cny_per_tonne" if structure == "BASIS_SWAP"
                          else "future_path_cny_per_tonne")
            paths = {row["scenario_id"]: row[path_field]
                     for row in fixture["scenario_set"]["scenarios"]}
        if len(paths) != len(fixture["scenario_set"]["scenarios"]):
            return _rejected("DUPLICATE_SCENARIO_ID")
        for name, base in baseline["scenarios"].items():
            path = paths[name]
            if len(path) != len(quantities):
                return _rejected("SWAP_SCENARIO_PERIOD_MISMATCH")
            cash = math.fsum(q * (p - fixed)
                             for q, p in zip(quantities, path))
            scenarios[name] = {
                "baseline_cny": base["baseline_cny"],
                "strategy_cashflow_cny": cash,
                "adopted_cny": base["baseline_cny"] + cash - credit - fee,
            }
        return {
            "status": "TEST_ONLY_CALCULATED", "classification": "SYNTHETIC_TEST_ONLY",
            "company_id": raw["company_id"], "generation_id": raw["generation_id"],
            "swap_term_id": term["term_id"],
            "period_quantities_tonnes": quantities,
            **({"index_weights": index_weights} if index_weights is not None else {}),
            "theoretical_present_value_cny": priced.present_value,
            "credit_charge_cny": credit, "fee_cny": fee,
            "scenarios": scenarios,
            "unverified_stages": ["production_model_route", "formal_ModelRun",
                                  "quantified_DerivativesBundle"],
        }
    except (KeyError, TypeError, ValueError, StopIteration, IndexError) as error:
        return _rejected(type(error).__name__ + ":" + str(error))


def run_basis_swap_vertical(fixture: dict) -> dict:
    """Test-only basis payoff mapped from explicit period basis quotes."""
    return run_swap_vertical(fixture, structure="BASIS_SWAP")


def run_index_swap_vertical(fixture: dict) -> dict:
    """Test-only index payoff mapped from two quoted component curves."""
    return run_swap_vertical(fixture, structure="INDEX_SWAP")


if __name__ == "__main__":
    from all_products import _matrix, build_scenario
    product = next(p for p in _matrix()["products"]
                   if p["product_code"] == "COMMODITY_LINEAR")
    result = run_forward_vertical(build_scenario(product, "FORWARD"))
    if result["status"] != "TEST_ONLY_CALCULATED":
        raise ValueError(str(result))
    (HERE / "单企业矩阵远期运行结果.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    swap = run_swap_vertical(build_scenario(product, "FIXED_FLOATING_SWAP"))
    if swap["status"] != "TEST_ONLY_CALCULATED":
        raise ValueError(str(swap))
    (HERE / "单企业矩阵固定浮动互换运行结果.json").write_text(
        json.dumps(swap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    basis = run_basis_swap_vertical(build_scenario(product, "BASIS_SWAP"))
    if basis["status"] != "TEST_ONLY_CALCULATED":
        raise ValueError(str(basis))
    (HERE / "单企业矩阵基差互换运行结果.json").write_text(
        json.dumps(basis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    index = run_index_swap_vertical(build_scenario(product, "INDEX_SWAP"))
    if index["status"] != "TEST_ONLY_CALCULATED":
        raise ValueError(str(index))
    (HERE / "单企业矩阵指数互换运行结果.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
