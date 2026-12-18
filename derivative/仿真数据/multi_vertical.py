"""Strict test-only bridge from matrix multi-underlying terms to one enterprise.

The frozen scenario payoffs are deterministic. Quoted premium is an upfront
synthetic cash cost; no stochastic model price or production ModelRun is made.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from app.derivative.pricing_multi import BasketPayoff, BestWorstPayoff, SpreadPayoff
from futures_vertical import run_futures_vertical


def _reject(issue: str) -> dict:
    return {"status": "INPUT_REJECTED", "classification": "SYNTHETIC_TEST_ONLY",
            "issues": [issue]}


def _claim(fields: dict, name: str):
    field = fields[name]
    if field["field_status"] in {"UNKNOWN", "NOT_APPLICABLE"} or field["value"] is None:
        raise ValueError(name + " missing")
    return field["value"]


def _number(value: object, name: str, *, positive=False, nonnegative=False) -> float:
    if (type(value) not in (int, float) or not math.isfinite(value) or
            positive and value <= 0 or nonnegative and value < 0):
        raise ValueError(name + " invalid")
    return float(value)


def _node(node: dict, op: str, *, size: int | None = None) -> list[dict]:
    if node["op"] != op or node.get("unit") != "CNY/tonne" or node.get("currency") != "CNY":
        raise ValueError("PAYOFF_EXPRESSION_MISMATCH")
    args = node.get("args", [])
    if size is not None and len(args) != size:
        raise ValueError("PAYOFF_EXPRESSION_MISMATCH")
    return args


def _ref(node: dict, op: str, expected: str) -> None:
    _node(node, op, size=0)
    if node.get("ref_id") != expected:
        raise ValueError("PAYOFF_EXPRESSION_MISMATCH")


def _payoff(structure: str, fields: dict, refs: list[str], strike: float):
    definition = _claim(fields, "payoff_definition")
    expected_kind = ("EXPLICIT_MULTI_UNDERLYING_FIXING_PAYOFF" if structure == "CALENDAR_SPREAD"
                     else "EXPLICIT_MULTI_UNDERLYING_EXPIRY_PAYOFF")
    if (definition["expression_kind"] != expected_kind or
            definition["product_code"] != "MULTI_UNDERLYING_OPTION" or
            definition["structure_code"] != structure or
            definition["result_unit"] != "CNY/tonne" or
            definition["result_currency"] != "CNY"):
        raise ValueError("PAYOFF_DEFINITION_NOT_CONNECTED")
    (difference,) = _node(definition["expression"], "POSITIVE_PART", size=1)
    underlying, constant = _node(difference, "SUBTRACT", size=2)
    _node(constant, "CONSTANT", size=0)
    if _number(constant["value"], "payoff strike") != strike:
        raise ValueError("PAYOFF_STRIKE_MISMATCH")
    if structure == "BASKET":
        args = _node(underlying, "WEIGHTED_AVERAGE", size=2)
        weights = _claim(fields, "weights_or_spread_direction")["weights"]
        if (len(weights) != 2 or any(_number(w, "weight", nonnegative=True) < 0 for w in weights)
                or not math.isclose(math.fsum(weights), 1, abs_tol=1e-12)
                or underlying.get("weights") != weights):
            raise ValueError("BASKET_WEIGHTS_MISMATCH")
        _ref(args[0], "MARKET_REF", "SYN_FUTURE_PRICE")
        _ref(args[1], "MARKET_REF", "SYN_SECOND_FUTURE")
        return BasketPayoff(tuple(weights), strike, "CALL", 1), (1, 1)
    if structure in {"COMMODITY_SPREAD", "CALENDAR_SPREAD"}:
        left, right = _node(underlying, "SUBTRACT", size=2)
        direction = _claim(fields, "weights_or_spread_direction")["spread_direction"]
        if direction != "FIRST_MINUS_SECOND":
            raise ValueError("SPREAD_DIRECTION_MISMATCH")
        if structure == "CALENDAR_SPREAD":
            indices = _claim(fields, "calendar_fixing_indices")
            if indices != [0, 1]:
                raise ValueError("CALENDAR_FIXING_MISMATCH")
            _ref(left, "FIXING_REF", "SYN_FUTURE_T1")
            _ref(right, "FIXING_REF", "SYN_SECOND_FUTURE")
            # First leg is fixed at T1, second at T2. Each path supplied below
            # is reduced to its contractual fixing on the common two-point grid.
            return SpreadPayoff(0, 1, strike, "CALL", 1), tuple(indices)
        _ref(left, "MARKET_REF", "SYN_FUTURE_PRICE")
        _ref(right, "MARKET_REF", "SYN_SECOND_FUTURE")
        return SpreadPayoff(0, 1, strike, "CALL", 1), (1, 1)
    if structure in {"BEST_OF", "WORST_OF"}:
        args = _node(underlying, "MAX" if structure == "BEST_OF" else "MIN", size=2)
        _ref(args[0], "MARKET_REF", "SYN_FUTURE_PRICE")
        _ref(args[1], "MARKET_REF", "SYN_SECOND_FUTURE")
        return BestWorstPayoff("BEST" if structure == "BEST_OF" else "WORST",
                               strike, "CALL", 1), (1, 1)
    raise ValueError("UNSUPPORTED_MULTI_STRUCTURE")


def run_multi_vertical(fixture: dict) -> dict:
    """Calculate frozen path cashflows after identity, term and quote gates."""
    try:
        baseline = run_futures_vertical(fixture)
        if baseline["status"] != "TEST_ONLY_CALCULATED":
            return _reject("BASELINE_" + ",".join(baseline["issues"]))
        raw = fixture["input_bundle"]
        term = raw["terms_catalog"][0]
        fields = term["fields"]
        structure = fixture["manifest"]["structure"]
        refs = term["underlying_refs"]
        if (term["product_code"] != "MULTI_UNDERLYING_OPTION" or
                term["feature_ids"] != [structure] or term["venue_type"] != "OTC" or
                refs != ["SYN_FUTURE_001", "SYN_FUTURE_002"] or
                _claim(fields, "all_underlying_refs") != refs or
                _claim(fields, "multi_payoff_kind") != structure or
                _claim(fields, "cross_currency_rule") != "SAME_CNY_NO_FX" or
                _claim(fields, "option_type") != "CALL"):
            return _reject("MULTI_TERM_MISMATCH")
        context = next(c for c in raw["contracting_contexts"]
                       if c["context_id"] == term["contracting_context_ref"])
        if context["venue_type"] != "OTC" or not context["counterparty_id"]:
            return _reject("MULTI_COUNTERPARTY_MISSING")
        fixing = _claim(fields, "synchronous_fixings")
        if fixing != {"dates": ["2030-04-01", "2030-07-01"], "timezone": "+08:00"}:
            return _reject("MULTI_FIXING_MISMATCH")
        schedule = _claim(fields, "notional_schedule")
        if len(schedule["rows"]) != 1 or schedule["rows"][0]["unit"] != "tonne":
            return _reject("MULTI_NOTIONAL_MISMATCH")
        quantity = _number(schedule["rows"][0]["quantity"], "quantity", positive=True)
        if quantity != baseline["residual_tonnes"]:
            return _reject("MULTI_QUANTITY_MISMATCH")
        multiplier = _number(_claim(fields, "contract_multiplier"), "multiplier", positive=True)
        lots = quantity / multiplier
        if not lots.is_integer():
            return _reject("MULTI_LOT_MISMATCH")
        strike = _number(_claim(fields, "strike"), "strike", positive=True)
        payoff, fixing_indices = _payoff(structure, fields, refs, strike)
        market = raw["market_snapshots"][0]
        quotes = market["quotes"]
        by_id = {q["quote_id"]: q for q in quotes}
        if len(by_id) != len(quotes):
            return _reject("DUPLICATE_QUOTE_ID")
        price_refs = ("SYN_FUTURE_T1", "SYN_SECOND_FUTURE") if structure == "CALENDAR_SPREAD" else (
            "SYN_FUTURE_PRICE", "SYN_SECOND_FUTURE")
        component_prices = []
        for i, ref in enumerate(price_refs):
            q = by_id[ref]
            qf = q["fields"]
            convention = _claim(qf, "quote_convention")
            if (_claim(qf, "quote_unit") != "CNY/tonne" or
                    _claim(qf, "quote_currency") != "CNY" or
                    convention["instrument_ref"] != refs[i] or
                    convention["tenor_or_expiry"] != fixing["dates"][fixing_indices[i]] or
                    q["quote_kind"] != "INDICATIVE"):
                return _reject("COMPONENT_QUOTE_CONTEXT_MISMATCH")
            component_prices.append(_number(_claim(qf, "price_or_volatility"),
                                            "component price", positive=True))
        premium_terms = _claim(fields, "premium_and_fees")
        if premium_terms.get("theoretical_price_is_not_market_quote") is not True:
            return _reject("PREMIUM_CONVENTION_MISSING")
        ask = by_id[premium_terms["premium_quote_ref"]]
        ask_fields = ask["fields"]
        ask_convention = _claim(ask_fields, "quote_convention")
        expiry = _claim(fields, "exercise_rule")["deadline"][:10]
        if (ask["quote_kind"] != "EXECUTABLE_ASK" or
                _claim(ask_fields, "bid_ask_side") != "ASK" or
                _claim(ask_fields, "market_state") != "SYNTHETIC_OPEN" or
                _claim(ask_fields, "quote_unit") != "CNY/tonne" or
                _claim(ask_fields, "quote_currency") != "CNY" or
                ask_convention["instrument_ref"] != term["term_id"] or
                ask_convention["strike"] != strike or
                ask_convention["tenor_or_expiry"] != expiry or
                ask_convention.get("option_type") != "CALL" or
                ask_convention.get("structure") != structure or
                _number(_claim(ask_fields, "quoted_quantity"), "quote depth") < lots):
            return _reject("PREMIUM_QUOTE_CONTEXT_MISMATCH")
        fee_quote = by_id[premium_terms["fee_quote_ref"]]
        fee_fields = fee_quote["fields"]
        fee_convention = _claim(fee_fields, "quote_convention")
        if (_claim(fee_fields, "quote_unit") != "CNY/lot" or
                _claim(fee_fields, "quote_currency") != "CNY" or
                fee_convention["instrument_ref"] != term["term_id"] or
                fee_convention["quote_basis"] != "EXCHANGE_FEE" or
                fee_convention["price_or_vol_kind"] != "PRICE"):
            return _reject("FEE_QUOTE_CONTEXT_MISMATCH")
        premium = _number(_claim(ask_fields, "price_or_volatility"),
                          "premium", nonnegative=True) * quantity
        fee = _number(_claim(fee_fields, "price_or_volatility"),
                      "fee", nonnegative=True) * lots
        scenarios = {}
        for row in fixture["scenario_set"]["scenarios"]:
            name = row["scenario_id"]
            paths = (row["future_path_cny_per_tonne"],
                     row["second_future_path_cny_per_tonne"])
            if len(paths[0]) != 2 or len(paths[1]) != 2:
                return _reject("JOINT_SCENARIO_PATH_MISMATCH")
            levels = [(_number(path[0], "path price", positive=True),
                       _number(path[1], "path price", positive=True)) for path in paths]
            if name == "BASE" and any(
                    levels[i][fixing_indices[i]] != component_prices[i]
                    for i in range(2)):
                return _reject("BASE_COMPONENT_PRICE_MISMATCH")
            fixed = [[levels[i][fixing_indices[i]]] * 2 for i in range(2)]
            payoff_cny = quantity * payoff(fixed)
            business = baseline["scenarios"][name]["baseline_cny"]
            scenarios[name] = {
                "baseline_cny": business,
                "first_fixing_cny_per_tonne": fixed[0][-1],
                "second_fixing_cny_per_tonne": fixed[1][-1],
                "option_payoff_cny": payoff_cny,
                "adopted_cny": business + payoff_cny - premium - fee,
            }
        if set(scenarios) != {"BASE", "UP", "DOWN"}:
            return _reject("FROZEN_SCENARIOS_MISSING")
        return {"status": "TEST_ONLY_CALCULATED", "classification": "SYNTHETIC_TEST_ONLY",
                "company_id": raw["company_id"], "generation_id": raw["generation_id"],
                "term_id": term["term_id"], "structure": structure,
                "residual_tonnes": quantity, "strike_cny_per_tonne": strike,
                "premium_cny": premium, "fee_cny": fee,
                "component_quote_refs": list(price_refs), "component_prices_cny_per_tonne": component_prices,
                "scenarios": scenarios,
                "unverified_stages": ["production_model_route", "formal_ModelRun",
                                      "quantified_DerivativesBundle"],
                "pricing_status": "NOT_PRICED_CORRELATION_NOT_USED"}
    except (KeyError, TypeError, ValueError, IndexError, StopIteration, OverflowError) as error:
        return _reject(str(error))
