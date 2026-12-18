"""Test-only bridge from matrix combination legs to one synthetic enterprise baseline.

The source matrix remains PLANNED. This module reads its actual leg terms and
per-leg executable bid/ask fields; it never creates a production ModelRun.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from futures_vertical import run_futures_vertical


def _reject(code: str) -> dict:
    return {"status": "INPUT_REJECTED", "classification": "SYNTHETIC_TEST_ONLY",
            "issues": [code], "product_support_status": "PLANNED"}


def _value(fields: dict, name: str):
    field = fields[name]
    if field["field_status"] != "SYNTHETIC_TEST_ONLY" or field["value"] is None:
        raise ValueError("FIELD_UNAVAILABLE:" + name)
    return field["value"]


def _number(value, name: str, *, positive: bool = False) -> float:
    if (type(value) not in (int, float) or not math.isfinite(value) or
            (value <= 0 if positive else value < 0)):
        raise ValueError("INVALID_NUMBER:" + name)
    return float(value)


def _shape(code: str, structure: str, legs: list[dict]) -> str | None:
    signature = [(x["option_type"], x["side"], x["ratio"], x["strike"])
                 for x in legs]
    expected = {
        ("STRADDLE", "CALL_AND_PUT_SAME_STRIKE"):
            [("CALL", "LONG", 1, 100000), ("PUT", "LONG", 1, 100000)],
        ("STRANGLE", "CALL_AND_PUT_DIFFERENT_STRIKES"):
            [("PUT", "LONG", 1, 95000), ("CALL", "LONG", 1, 105000)],
        ("STRIP", "TERM_DEFINED_PUT_HEAVY_COMBINATION"):
            [("PUT", "LONG", 2, 100000), ("CALL", "LONG", 1, 100000)],
        ("STRAP", "TERM_DEFINED_CALL_HEAVY_COMBINATION"):
            [("PUT", "LONG", 1, 100000), ("CALL", "LONG", 2, 100000)],
        ("BUTTERFLY_SPREAD", "CALL_BUTTERFLY"):
            [("CALL", "LONG", 1, 90000), ("CALL", "SHORT", 2, 100000),
             ("CALL", "LONG", 1, 110000)],
        ("BUTTERFLY_SPREAD", "PUT_BUTTERFLY"):
            [("PUT", "LONG", 1, 90000), ("PUT", "SHORT", 2, 100000),
             ("PUT", "LONG", 1, 110000)],
        ("BUTTERFLY_SPREAD", "OTHER_VERIFIED_LEG_FORM"):
            [("CALL", "LONG", 1, 90000), ("CALL", "SHORT", 2, 100000),
             ("CALL", "LONG", 1, 110000)],
        ("BULL_SPREAD", "BULL_CALL"):
            [("CALL", "LONG", 1, 95000), ("CALL", "SHORT", 1, 105000)],
        ("BULL_SPREAD", "BULL_PUT"):
            [("PUT", "LONG", 1, 95000), ("PUT", "SHORT", 1, 105000)],
        ("BULL_SPREAD", "OTHER_VERIFIED_LEG_FORM"):
            [("CALL", "LONG", 1, 95000), ("CALL", "SHORT", 1, 105000)],
        ("BEAR_SPREAD", "BEAR_CALL"):
            [("CALL", "SHORT", 1, 95000), ("CALL", "LONG", 1, 105000)],
        ("BEAR_SPREAD", "BEAR_PUT"):
            [("PUT", "SHORT", 1, 95000), ("PUT", "LONG", 1, 105000)],
        ("BEAR_SPREAD", "OTHER_VERIFIED_LEG_FORM"):
            [("CALL", "SHORT", 1, 95000), ("CALL", "LONG", 1, 105000)],
    }
    target = expected.get((code, structure))
    if target is None:
        return "UNSUPPORTED_COMBINATION_STRUCTURE"
    if signature != target:
        return "COMBINATION_LEG_SHAPE_MISMATCH"
    return None


def _payoff_expression(node: dict, future: float) -> float:
    op = node["op"]
    if op == "CONSTANT":
        value = node["value"]
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("INVALID_NUMBER:payoff_constant")
        return float(value)
    if op == "MARKET_REF" and node["ref_id"] == "SYN_FUTURE_PRICE":
        return future
    args = [_payoff_expression(arg, future) for arg in node["args"]]
    if op == "ADD":
        return sum(args)
    if op == "SUBTRACT" and len(args) == 2:
        return args[0] - args[1]
    if op == "MULTIPLY" and len(args) == 2:
        return args[0] * args[1]
    if op == "POSITIVE_PART" and len(args) == 1:
        return max(args[0], 0)
    raise ValueError("UNSUPPORTED_PAYOFF_EXPRESSION")


def run_combination_vertical(fixture: dict) -> dict:
    try:
        baseline = run_futures_vertical(fixture)
        if baseline["status"] != "TEST_ONLY_CALCULATED":
            return _reject("BASELINE_" + ",".join(baseline["issues"]))
        raw = fixture["input_bundle"]
        manifest = fixture["manifest"]
        term = raw["terms_catalog"][0]
        fields = term["fields"]
        code, structure = term["product_code"], term["feature_ids"][0]
        if (manifest["scenario_id"] != code + "__" + structure or
                manifest["base_fixture_ref"] != "单企业业务基线.json" or
                manifest["real_company_or_market_data_used"] is not False or
                term["underlying_refs"] != ["SYN_FUTURE_001"] or
                term["venue_type"] != "OTC" or
                _value(fields, "settlement_rule")["kind"] != "CASH" or
                _value(fields, "exercise_rule")["style"] != "EUROPEAN"):
            return _reject("COMBINATION_CONTEXT_MISMATCH")
        quantity = _number(_value(fields, "notional_schedule")["rows"][0]["quantity"],
                           "quantity", positive=True)
        multiplier = _number(_value(fields, "contract_multiplier"), "multiplier",
                             positive=True)
        if quantity != baseline["residual_tonnes"] or quantity / multiplier != int(quantity / multiplier):
            return _reject("COMBINATION_QUANTITY_MISMATCH")
        legs = _value(fields, "leg_terms")
        if not isinstance(legs, list) or len(legs) < 2:
            return _reject("COMBINATION_LEGS_MISSING")
        shape_issue = _shape(code, structure, legs)
        if shape_issue:
            return _reject(shape_issue)
        if (_value(fields, "leg_sides") != [leg["side"] for leg in legs] or
                _value(fields, "leg_ratios") != [leg["ratio"] for leg in legs] or
                any(leg["expiry"] != _value(fields, "common_expiry") for leg in legs)):
            return _reject("COMBINATION_LEG_MIRROR_MISMATCH")
        premium_terms = _value(fields, "premium_and_fees")
        if (premium_terms["premium_derivation"] != "SUM_EXECUTABLE_LEG_QUOTES" or
                premium_terms["fee_application"] != "PER_LEG_LOT" or
                len(premium_terms["leg_quote_refs"]) != len(legs)):
            return _reject("PREMIUM_CONVENTION_MISSING")
        quotes = raw["market_snapshots"][0]["quotes"]
        by_id = {quote["quote_id"]: quote for quote in quotes}
        if len(by_id) != len(quotes):
            return _reject("DUPLICATE_QUOTE_ID")
        snapshot_time = raw["market_snapshots"][0]["observed_at"]
        leg_cashflows = []
        premium = 0.0
        lots_total = 0.0
        for index, leg in enumerate(legs, 1):
            ratio = _number(leg["ratio"], "leg_ratio", positive=True)
            lots = quantity / multiplier * ratio
            if lots != int(lots):
                return _reject("COMBINATION_LOT_MISMATCH")
            pair = {}
            refs = premium_terms["leg_quote_refs"][index - 1]
            if (refs["leg_number"] != index or
                    refs["bid_quote_ref"] != f"SYN_LEG_{index}_BID" or
                    refs["ask_quote_ref"] != f"SYN_LEG_{index}_ASK"):
                return _reject("LEG_QUOTE_REFS_MISMATCH")
            for side in ("BID", "ASK"):
                quote_id = refs["bid_quote_ref" if side == "BID" else "ask_quote_ref"]
                quote = by_id[quote_id]
                qfields = quote["fields"]
                convention = _value(qfields, "quote_convention")
                if (quote["quote_kind"] != "EXECUTABLE_" + side or
                        quote["commodity_id"] != raw["exposure_inputs"][0]["commodity_id"] or
                        _value(qfields, "bid_ask_side") != side or
                        _value(qfields, "market_state") != "TEST_ONLY" or
                        _value(qfields, "quote_unit") != "CNY/tonne" or
                        _value(qfields, "quote_currency") != "CNY" or
                        _value(qfields, "quoted_quantity") < lots or
                        qfields["quoted_quantity"]["unit"] != "lot" or
                        qfields["price_or_volatility"]["observed_at"] != snapshot_time or
                        convention["instrument_ref"] != f"{term['term_id']}_LEG_{index}" or
                        convention["quote_basis"] != "PREMIUM" or
                        convention["tenor_or_expiry"] != leg["expiry"] or
                        convention["strike"] != leg["strike"] or
                        convention["option_type"] != leg["option_type"] or
                        convention["bid_ask_side"] != side):
                    return _reject("LEG_QUOTE_CONTEXT_MISMATCH")
                pair[side] = (quote_id, _number(_value(qfields, "price_or_volatility"),
                                                 "leg_quote"))
            if pair["BID"][1] > pair["ASK"][1]:
                return _reject("CROSSED_LEG_QUOTE")
            side = leg["side"]
            quote_id, price = pair["ASK" if side == "LONG" else "BID"]
            signed_cost = (1 if side == "LONG" else -1) * price * quantity * ratio
            premium += signed_cost
            lots_total += lots
            leg_cashflows.append({"leg_number": index, "option_type": leg["option_type"],
                                  "strike": leg["strike"], "side": side, "ratio": ratio,
                                  "quote_id": quote_id, "unit_price_cny_per_tonne": price,
                                  "premium_cost_cny": signed_cost})
        fee_quote = by_id[premium_terms["fee_quote_ref"]]
        fee_convention = _value(fee_quote["fields"], "quote_convention")
        if (_value(fee_quote["fields"], "quote_unit") != "CNY/lot" or
                _value(fee_quote["fields"], "quote_currency") != "CNY" or
                fee_convention["instrument_ref"] != term["term_id"] or
                fee_convention["quote_basis"] != "EXECUTION_FEE"):
            return _reject("FEE_QUOTE_CONTEXT_MISMATCH")
        fee = _number(_value(fee_quote["fields"], "price_or_volatility"),
                      "fee") * lots_total
        payoff_definition = _value(fields, "payoff_definition")
        if (payoff_definition["expression_kind"] != "EXPLICIT_OPTION_LEG_SUM" or
                payoff_definition["product_code"] != code or
                payoff_definition["structure_code"] != structure):
            return _reject("PAYOFF_DEFINITION_MISMATCH")
        scenarios = {}
        if set(baseline["scenarios"]) != {"BASE", "UP", "DOWN"}:
            return _reject("SCENARIO_SET_MISMATCH")
        for name, row in baseline["scenarios"].items():
            future = row["future_cny_per_tonne"]
            unit_payoff = sum((1 if leg["side"] == "LONG" else -1) *
                leg["ratio"] * max((future - leg["strike"]) if leg["option_type"] == "CALL"
                                   else (leg["strike"] - future), 0) for leg in legs)
            if _payoff_expression(payoff_definition["expression"], future) != unit_payoff:
                return _reject("PAYOFF_EXPRESSION_LEG_MISMATCH")
            payoff = quantity * unit_payoff
            scenarios[name] = {"future_cny_per_tonne": future,
                               "baseline_cny": row["baseline_cny"],
                               "option_payoff_cny": payoff,
                               "adopted_cny": row["baseline_cny"] + payoff - premium - fee}
        return {"status": "TEST_ONLY_CALCULATED",
                "classification": "SYNTHETIC_TEST_ONLY",
                "product_support_status": "PLANNED",
                "company_id": raw["company_id"], "generation_id": raw["generation_id"],
                "term_id": term["term_id"], "structure": structure,
                "residual_tonnes": quantity, "leg_cashflows": leg_cashflows,
                "premium_cny": premium, "fee_cny": fee,
                "scenarios": scenarios,
                "unverified_stages": ["simultaneous_leg_execution",
                                      "production_model_route",
                                      "formal_ModelRun", "quantified_DerivativesBundle"]}
    except (KeyError, TypeError, ValueError, IndexError, OverflowError) as error:
        return _reject(type(error).__name__ + ":" + str(error))
