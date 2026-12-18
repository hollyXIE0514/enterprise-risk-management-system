"""Test-only early-exercise term, model-grid and enterprise-path bridge.

The declared first-in-the-money policy is a test policy, not an assertion of
optimal American exercise or an independently validated production route.
"""

from __future__ import annotations

import math
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from app.derivative.pricing_tree import price_binomial_option
from all_products import audit_scenario
from futures_vertical import run_futures_vertical


EARLY_STRUCTURES = {"AMERICAN_CALL", "AMERICAN_PUT", "BERMUDAN_CALL", "BERMUDAN_PUT"}
UNCONNECTED_STRUCTURES = {"CAP", "FLOOR", "COLLAR", "COMMODITY_SWAPTION"}


def _reject(reason: str) -> dict:
    return {"status": "INPUT_REJECTED", "classification": "SYNTHETIC_TEST_ONLY",
            "product_support_status": "PLANNED", "issues": [reason]}


def _unconnected(reason: str) -> dict:
    return {"status": "NOT_CONNECTED", "classification": "SYNTHETIC_TEST_ONLY",
            "product_support_status": "PLANNED", "issues": [reason]}


def _claim(fields: dict, name: str):
    item = fields[name]
    if item["field_status"] in {"UNKNOWN", "NOT_APPLICABLE"} or item["value"] is None:
        raise ValueError(name + " missing")
    return item["value"]


def _number(value: object, name: str, *, positive: bool = False) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or (positive and value <= 0):
        raise ValueError(name + " invalid")
    return float(value)


def _quote(quotes: dict, ref: str, unit: str) -> tuple[dict, float]:
    quote = quotes[ref]
    fields = quote["fields"]
    if _claim(fields, "quote_unit") != unit or _claim(fields, "quote_currency") != "CNY":
        raise ValueError(ref + " quote unit/currency mismatch")
    return quote, _number(_claim(fields, "price_or_volatility"), ref)


def _next_business_day(day: date) -> date:
    result = day + timedelta(days=1)
    while result.weekday() >= 5:
        result += timedelta(days=1)
    return result


def _payoff_definition_matches(payoff: dict, structure: str, right: str, strike: float) -> bool:
    if (payoff["expression_kind"] != "EXPLICIT_VANILLA_EXERCISE_PAYOFF" or
            payoff["structure_code"] != structure or payoff["product_code"] != "VANILLA_OPTION" or
            payoff["result_unit"] != "CNY/tonne" or payoff["result_currency"] != "CNY"):
        return False
    outer = payoff["expression"]
    if outer["op"] != "POSITIVE_PART" or len(outer["args"]) != 1:
        return False
    difference = outer["args"][0]
    if difference["op"] != "SUBTRACT" or len(difference["args"]) != 2:
        return False
    left, right_node = difference["args"]
    market = left if right == "CALL" else right_node
    constant = right_node if right == "CALL" else left
    return (market["op"] == "MARKET_REF" and market["ref_id"] == "SYN_FUTURE_PRICE" and
            constant["op"] == "CONSTANT" and constant["value"] == strike)


def run_vanilla_vertical(fixture: dict) -> dict:
    """Value an explicit early-exercise test term and replay a declared policy."""
    try:
        manifest = fixture["manifest"]
        structure = manifest["structure"]
        if manifest["classification"] != "SYNTHETIC_TEST_ONLY" or manifest["product_code"] != "VANILLA_OPTION":
            return _reject("VANILLA_MANIFEST_MISMATCH")
        if structure in UNCONNECTED_STRUCTURES:
            return _unconnected("PERIODIC_OR_SWAPTION_RUNTIME_MAPPING_NOT_CONNECTED")
        if structure not in EARLY_STRUCTURES:
            return _unconnected("UNSUPPORTED_VANILLA_STRUCTURE")
        structural = audit_scenario(fixture)
        if structural["status"] != "STRUCTURAL_FIXTURE_READY":
            return _reject("STRUCTURAL_GATE_" + ",".join(structural["issues"]))
        baseline = run_futures_vertical(fixture)
        if baseline["status"] != "TEST_ONLY_CALCULATED":
            return _reject("BASELINE_" + ",".join(baseline["issues"]))
        raw = fixture["input_bundle"]
        term = raw["terms_catalog"][0]
        fields = term["fields"]
        style, right = structure.split("_")
        if (term["product_code"] != "VANILLA_OPTION" or term["feature_ids"] != [structure] or
                term["venue_type"] != "OTC" or term["underlying_refs"] != ["SYN_FUTURE_001"] or
                _claim(fields, "option_type") != right or
                _claim(fields, "underlying_on_exercise") !=
                {"kind": "CASH_SETTLED_FUTURE", "ref": "SYN_FUTURE_001"} or
                _claim(fields, "settlement_rule")["kind"] != "CASH" or
                _claim(fields, "settlement_rule")["settlement_price_ref"] != "SYN_FUTURE_PRICE" or
                _claim(fields, "settlement_rule")["timing"] != "NEXT_BUSINESS_DAY_AFTER_EXERCISE" or
                _claim(fields, "payment_schedule")["payment_rule"] !=
                "NEXT_BUSINESS_DAY_AFTER_EXERCISE" or
                _claim(fields, "fixing_rule")["source"] != "SYN_FUTURE_PRICE"):
            return _reject("VANILLA_TERM_MISMATCH")
        context = next(c for c in raw["contracting_contexts"]
                       if c["context_id"] == term["contracting_context_ref"])
        if context["venue_type"] != "OTC" or not context["counterparty_id"]:
            return _reject("VANILLA_COUNTERPARTY_MISSING")
        schedule = _claim(fields, "exercise_schedule")
        rule = _claim(fields, "exercise_rule")
        expiry = date.fromisoformat(_claim(fields, "expiry"))
        observation = _claim(fields, "exercise_observation_rule")
        if (observation != {"price_ref": "SYN_FUTURE_PRICE",
                            "calendar": "MON_FRI_SYNTHETIC",
                            "first": "2030-01-02" if style == "AMERICAN" else "2030-04-01",
                            "last": expiry.isoformat()}):
            return _reject("EXERCISE_OBSERVATION_RULE_MISMATCH")
        exercise_times = [datetime.fromisoformat(x) for x in rule["exercise_times"]]
        exercise_dates = [x.date() for x in exercise_times]
        observation_schedule = _claim(fields, "observation_schedule")
        if (observation_schedule["times"] != rule["exercise_times"] or
                observation_schedule["price_source_ref"] != "SYN_FUTURE_PRICE"):
            return _reject("EXERCISE_OBSERVATION_SCHEDULE_MISMATCH")
        if (schedule["style"] != style or rule["style"] != style or
                rule["resulting_position_ref"] != "SYN_FUTURE_001" or
                rule["exercise_quantity_rule"] != "FULL" or
                not exercise_dates or exercise_dates != sorted(set(exercise_dates)) or
                exercise_dates[-1] != expiry or
                datetime.fromisoformat(rule["deadline"]).date() != expiry or
                any(x.utcoffset() is None for x in exercise_times)):
            return _reject("EXERCISE_RULE_SCHEDULE_MISMATCH")
        start = date.fromisoformat("2030-01-02")
        if style == "AMERICAN":
            if schedule["window"] != [start.isoformat(), expiry.isoformat()] or exercise_dates[0] != start or any(
                    x < start or x > expiry for x in exercise_dates):
                return _reject("AMERICAN_WINDOW_MISMATCH")
            if _claim(fields, "payment_schedule")["dates"] != []:
                return _reject("AMERICAN_PAYMENT_SCHEDULE_MISMATCH")
        elif (schedule["dates"] != [x.isoformat() for x in exercise_dates] or
              exercise_dates != [date.fromisoformat("2030-04-01"), expiry]):
            return _reject("BERMUDAN_GRID_MISMATCH")
        elif _claim(fields, "payment_schedule")["dates"] != ["2030-04-02", "2030-07-02"]:
            return _reject("BERMUDAN_PAYMENT_SCHEDULE_MISMATCH")
        quantity = _number(_claim(fields, "notional_schedule")["rows"][0]["quantity"],
                           "quantity", positive=True)
        if quantity != baseline["residual_tonnes"]:
            return _reject("VANILLA_QUANTITY_MISMATCH")
        multiplier = _number(_claim(fields, "contract_multiplier"), "multiplier", positive=True)
        lots = quantity / multiplier
        if lots != int(lots):
            return _reject("VANILLA_LOT_MISMATCH")
        strike = _number(_claim(fields, "strike"), "strike", positive=True)
        tenor = _number(_claim(fields, "time_to_expiry"), "tenor", positive=True)
        if not _payoff_definition_matches(_claim(fields, "payoff_definition"), structure, right, strike):
            return _reject("VANILLA_PAYOFF_MISMATCH")
        premium_terms = _claim(fields, "premium_and_fees")
        if premium_terms["theoretical_price_is_not_market_quote"] is not True:
            return _reject("PREMIUM_CONVENTION_MISSING")
        quote_list = raw["market_snapshots"][0]["quotes"]
        quotes = {q["quote_id"]: q for q in quote_list}
        if len(quotes) != len(quote_list):
            return _reject("DUPLICATE_QUOTE_ID")
        ask_quote, ask = _quote(quotes, premium_terms["premium_quote_ref"], "CNY/tonne")
        ask_fields = ask_quote["fields"]
        ask_convention = _claim(ask_fields, "quote_convention")
        if (ask_quote["quote_kind"] != "EXECUTABLE_ASK" or
                _claim(ask_fields, "bid_ask_side") != "ASK" or
                _claim(ask_fields, "market_state") != "SYNTHETIC_OPEN" or
                _number(_claim(ask_fields, "quoted_quantity"), "ask depth") < lots or
                ask < 0 or ask_convention["instrument_ref"] != term["term_id"] or
                ask_convention["option_type"] != right or
                ask_convention["exercise_style"] != style or
                ask_convention["strike"] != strike or
                ask_convention["tenor_or_expiry"] != expiry.isoformat()):
            return _reject("OPTION_ASK_CONTEXT_MISMATCH")
        vol_quote, vol = _quote(quotes, "SYN_OPTION_VOL", "annual_fraction")
        vol_convention = _claim(vol_quote["fields"], "quote_convention")
        if (vol < 0 or vol_convention["instrument_ref"] != term["term_id"] or
                vol_convention["option_type"] != right or
                vol_convention["exercise_style"] != style or
                vol_convention["volatility_model"] != "LOGNORMAL" or
                vol_convention["strike"] != strike or
                vol_convention["tenor_or_expiry"] != expiry.isoformat()):
            return _reject("OPTION_VOL_CONTEXT_MISMATCH")
        forward_quote, forward = _quote(quotes, "SYN_FUTURE_PRICE", "CNY/tonne")
        discount_quote, discount = _quote(quotes, "SYN_DISCOUNT_FACTOR", "fraction")
        _, fee_per_lot = _quote(quotes, premium_terms["fee_quote_ref"], "CNY/lot")
        forward_convention = _claim(forward_quote["fields"], "quote_convention")
        discount_convention = _claim(discount_quote["fields"], "quote_convention")
        if (forward_convention["instrument_ref"] != "SYN_FUTURE_001" or
                forward_convention["tenor_or_expiry"] != expiry.isoformat() or
                discount_convention["tenor_or_expiry"] != expiry.isoformat()):
            return _reject("VANILLA_FORWARD_DISCOUNT_CONTEXT_MISMATCH")
        if forward <= 0 or not 0 < discount <= 1 or fee_per_lot < 0:
            return _reject("VANILLA_MARKET_INPUT_INVALID")
        steps = (expiry - start).days
        # A dated American business-day window is an explicit finite grid.
        # The tree's AMERICAN mode includes weekends, so use its BERMUDAN
        # grid mode for both structures to respect the actual test terms.
        exercise_steps = tuple((x - start).days for x in exercise_dates)
        unit_value = price_binomial_option(forward, strike, -math.log(discount) / tenor,
                                           0.0, vol, tenor, right, "BERMUDAN", steps=steps,
                                           exercise_steps=exercise_steps)
        premium = ask * quantity
        fee = fee_per_lot * lots
        scenario_rows = fixture["scenario_set"]["scenarios"]
        if len({x["scenario_id"] for x in scenario_rows}) != len(scenario_rows):
            return _reject("DUPLICATE_SCENARIO_ID")
        scenarios = {}
        for row in scenario_rows:
            path = row["future_path_cny_per_tonne"]
            if (len(path) != 2 or path[-1] != row["future_cny_per_tonne"] or
                    any(_number(x, "path fixing", positive=True) <= 0 for x in path)):
                return _reject("VANILLA_SCENARIO_PATH_MISMATCH")
            observed = row["exercise_price_path"]
            observed_dates = [date.fromisoformat(item["date"]) for item in observed]
            observed_prices = [_number(item["future_cny_per_tonne"], "exercise price", positive=True)
                               for item in observed]
            by_day = dict(zip(observed_dates, observed_prices))
            if (len(by_day) != len(observed) or observed_dates != sorted(observed_dates) or
                    any(day.weekday() >= 5 for day in observed_dates) or
                    any(day not in by_day for day in exercise_dates) or
                    by_day[date.fromisoformat("2030-04-01")] != path[0] or
                    by_day[expiry] != path[1]):
                return _reject("EXERCISE_SCENARIO_PATH_MISMATCH")
            # The decision depends on prices observed through this date only.
            decision = next(((day, quantity * max(
                (price - strike) if right == "CALL" else (strike - price), 0.0))
                for day, price in ((day, by_day[day]) for day in exercise_dates)
                if ((price > strike) if right == "CALL" else (price < strike))), None)
            exercise_day, cash = decision if decision is not None else (None, 0.0)
            base = baseline["scenarios"][row["scenario_id"]]["baseline_cny"]
            scenarios[row["scenario_id"]] = {
                "baseline_cny": base, "observed_path_exercise_date":
                    exercise_day.isoformat() if exercise_day else None,
                "exercise_payment_date": _next_business_day(exercise_day).isoformat()
                    if exercise_day else None,
                "option_cashflow_cny": cash,
                "adopted_cny": base + cash - premium - fee,
            }
        return {
            "status": "TEST_ONLY_CALCULATED", "classification": "SYNTHETIC_TEST_ONLY",
            "product_support_status": "PLANNED", "company_id": raw["company_id"],
            "generation_id": raw["generation_id"], "option_term_id": term["term_id"],
            "structure": structure, "residual_tonnes": quantity,
            "theoretical_unit_value_cny_per_tonne": unit_value,
            "model_grid_mapping": "DECLARED_EXERCISE_DATES_ON_DAILY_BERMUDAN_TREE",
            "model_value_limit": "TREE_INTRINSIC_PAID_AT_EXERCISE_NODE;_NEXT_BUSINESS_DAY_SETTLEMENT_LAG_NOT_PRICED",
            "premium_cny": premium, "fee_cny": fee, "scenarios": scenarios,
            "scenario_exercise_policy": "FIRST_IN_THE_MONEY_ON_DECLARED_EXERCISE_GRID",
            "scenario_path_limit": "SYNTHETIC_WEEKDAY_PATH_NOT_OPTIMAL_EXERCISE_PROOF",
            "unverified_stages": ["production_model_route", "independent_model_validation",
                                  "formal_ModelRun", "quantified_DerivativesBundle"],
        }
    except (KeyError, TypeError, ValueError, IndexError, StopIteration, OverflowError) as error:
        return _reject(type(error).__name__ + ":" + str(error))
