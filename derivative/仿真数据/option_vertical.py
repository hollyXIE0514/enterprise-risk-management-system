"""Isolated matrix European option to one-company cash-flow comparison.

The option's theoretical Black 76 value is reported separately from the
synthetic ask premium. No production model route or ModelRun is asserted.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from app.derivative.pricing_analytic import price_black76
from futures_vertical import run_futures_vertical


def _number(value: object, name: str, *, positive: bool = False) -> float:
    if (type(value) not in (int, float) or not math.isfinite(value) or
            positive and value <= 0):
        raise ValueError(name + " must be a finite number")
    return float(value)


def _claim(fields: dict, name: str):
    claim = fields[name]
    if claim["field_status"] in {"UNKNOWN", "NOT_APPLICABLE"} or claim["value"] is None:
        raise ValueError(name + " is missing")
    return claim["value"]


def _rejected(reason: str) -> dict:
    return {"status": "INPUT_REJECTED", "classification": "SYNTHETIC_TEST_ONLY",
            "issues": [reason]}


def run_option_vertical(fixture: dict) -> dict:
    try:
        baseline = run_futures_vertical(fixture)
        if baseline["status"] != "TEST_ONLY_CALCULATED":
            return _rejected("BASELINE_" + ",".join(baseline["issues"]))
        raw = fixture["input_bundle"]
        term = raw["terms_catalog"][0]
        fields = term["fields"]
        right = _claim(fields, "option_type")
        if (term["product_code"] != "VANILLA_OPTION" or
                right not in {"CALL", "PUT"} or
                term["feature_ids"] != ["EUROPEAN_" + right] or
                term["venue_type"] != "EXCHANGE" or
                term["underlying_refs"] != ["SYN_FUTURE_001"] or
                _claim(fields, "exercise_rule")["style"] != "EUROPEAN" or
                _claim(fields, "settlement_rule")["kind"] != "CASH"):
            return _rejected("OPTION_TERM_MISMATCH")
        quantity = _number(_claim(fields, "notional_schedule")["rows"][0]["quantity"],
                           "option quantity", positive=True)
        if quantity != baseline["residual_tonnes"]:
            return _rejected("OPTION_QUANTITY_MISMATCH")
        multiplier = _number(_claim(fields, "contract_multiplier"),
                             "contract multiplier", positive=True)
        lots = quantity / multiplier
        if lots != int(lots):
            return _rejected("OPTION_LOT_MISMATCH")
        strike = _number(_claim(fields, "strike"), "strike", positive=True)
        tenor = _number(_claim(fields, "time_to_expiry"), "tenor", positive=True)
        premium_terms = _claim(fields, "premium_and_fees")
        if premium_terms.get("theoretical_price_is_not_market_quote") is not True:
            return _rejected("PREMIUM_CONVENTION_MISSING")
        quotes = raw["market_snapshots"][0]["quotes"]
        by_id = {q["quote_id"]: q for q in quotes}
        if len(by_id) != len(quotes):
            return _rejected("DUPLICATE_QUOTE_ID")
        ask = by_id[premium_terms["premium_quote_ref"]]
        ask_fields = ask["fields"]
        convention = _claim(ask_fields, "quote_convention")
        if (ask["quote_kind"] != "EXECUTABLE_ASK" or
                _claim(ask_fields, "bid_ask_side") != "ASK" or
                _claim(ask_fields, "market_state") != "SYNTHETIC_OPEN" or
                _claim(ask_fields, "quote_unit") != "CNY/tonne" or
                _claim(ask_fields, "quote_currency") != "CNY" or
                convention["instrument_ref"] != term["term_id"] or
                convention["option_type"] != right or
                convention["strike"] != strike or
                convention["tenor_or_expiry"] != _claim(fields, "expiry") or
                _number(_claim(ask_fields, "quoted_quantity"), "quote depth") < lots):
            return _rejected("OPTION_ASK_CONTEXT_MISMATCH")
        forward = _number(_claim(by_id["SYN_FUTURE_PRICE"]["fields"],
                                 "price_or_volatility"), "forward", positive=True)
        volatility = _number(_claim(by_id["SYN_OPTION_VOL"]["fields"],
                                    "price_or_volatility"), "volatility")
        discount = _number(_claim(by_id["SYN_DISCOUNT_FACTOR"]["fields"],
                                  "price_or_volatility"), "discount", positive=True)
        if volatility < 0 or discount > 1:
            return _rejected("OPTION_MARKET_INPUT_INVALID")
        fee = _number(_claim(by_id[premium_terms["fee_quote_ref"]]["fields"],
                             "price_or_volatility"), "fee")
        premium = _number(_claim(ask_fields, "price_or_volatility"),
                          "ask premium") * quantity
        unit_value = price_black76(forward, strike, volatility, tenor,
                                   discount, right)
        scenarios = {}
        for name, result in baseline["scenarios"].items():
            terminal = result["future_cny_per_tonne"]
            payoff = quantity * max((terminal - strike) if right == "CALL"
                                    else (strike - terminal), 0)
            scenarios[name] = {
                "future_cny_per_tonne": terminal,
                "baseline_cny": result["baseline_cny"],
                "option_payoff_cny": payoff,
                "adopted_cny": result["baseline_cny"] + payoff - premium - fee * lots,
            }
        return {
            "status": "TEST_ONLY_CALCULATED",
            "classification": "SYNTHETIC_TEST_ONLY",
            "company_id": raw["company_id"], "generation_id": raw["generation_id"],
            "option_term_id": term["term_id"], "residual_tonnes": quantity,
            "option_type": right,
            "theoretical_unit_value_cny_per_tonne": unit_value,
            "premium_cny": premium, "fee_cny": fee * lots,
            "scenarios": scenarios,
            "unverified_stages": ["production_model_route", "formal_ModelRun",
                                  "quantified_DerivativesBundle"],
        }
    except (KeyError, TypeError, ValueError, IndexError, OverflowError) as error:
        return _rejected(type(error).__name__ + ":" + str(error))


if __name__ == "__main__":
    from all_products import _matrix, build_scenario
    product = next(p for p in _matrix()["products"]
                   if p["product_code"] == "VANILLA_OPTION")
    for structure, filename in (
        ("EUROPEAN_CALL", "单企业矩阵欧式看涨运行结果.json"),
        ("EUROPEAN_PUT", "单企业矩阵欧式看跌运行结果.json"),
    ):
        result = run_option_vertical(build_scenario(product, structure))
        if result["status"] != "TEST_ONLY_CALCULATED":
            raise ValueError(str(result))
        (HERE / filename).write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
