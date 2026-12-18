"""Test-only catalogue cases for every structure in the draft product matrix.

These are data/contract gate vectors. They do not certify any pricing route.
"""

from __future__ import annotations

import copy
import json
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.derivative.input_acceptance import accept_input_bundle

from complete_fixture import _history
from enterprise_case import build_enterprise_case
from simulate import _digest, _field, _quote, _schedule, validation_projection

MATRIX_PATH = ROOT / "docs/d0/commodity-product-matrix.json"


def _matrix() -> dict:
    return json.loads(MATRIX_PATH.read_text(encoding="utf-8"))


def _legs(code: str, structure: str) -> list[dict]:
    """Explicit option legs for the seven named combinations and vanilla strips."""
    call = lambda strike, side="LONG", ratio=1: {
        "option_type": "CALL", "side": side, "ratio": ratio,
        "strike": strike, "expiry": "2030-07-01",
    }
    put = lambda strike, side="LONG", ratio=1: {
        "option_type": "PUT", "side": side, "ratio": ratio,
        "strike": strike, "expiry": "2030-07-01",
    }
    forms = {
        "STRADDLE": [call(100000), put(100000)],
        "STRANGLE": [put(95000), call(105000)],
        "STRIP": [put(100000, ratio=2), call(100000)],
        "STRAP": [put(100000), call(100000, ratio=2)],
        "BUTTERFLY_SPREAD": [call(90000), call(100000, "SHORT", 2),
                             call(110000)],
        "BULL_SPREAD": [call(95000), call(105000, "SHORT")],
        "BEAR_SPREAD": [call(95000, "SHORT"), call(105000)],
    }
    if code == "BUTTERFLY_SPREAD" and structure == "PUT_BUTTERFLY":
        return [put(90000), put(100000, "SHORT", 2), put(110000)]
    if code == "BULL_SPREAD" and structure == "BULL_PUT":
        return [put(95000), put(105000, "SHORT")]
    if code == "BEAR_SPREAD" and structure == "BEAR_PUT":
        return [put(95000, "SHORT"), put(105000)]
    return copy.deepcopy(forms.get(code, [call(100000)]))


def _terms(code: str, structure: str) -> dict:
    """Concrete contract values, shared only where the same rule applies."""
    legs = _legs(code, structure)
    dates = ["2030-04-01", "2030-07-01"]
    option_type = "PUT" if "PUT" in structure or structure == "FLOOR" else "CALL"
    values = {
        "price_index": {"ref": "SYN_FUTURE_PRICE", "fixing": "settlement"},
        "fixing_schedule": {"dates": dates, "timezone": "+08:00"},
        "delivery_schedule": {"dates": dates, "unit": "tonne"},
        "payment_schedule": {"dates": ["2030-04-02", "2030-07-02"]},
        "margin_or_collateral_rule": {"rate_quote_ref": "SYN_MARGIN_RATE", "daily": True},
        "option_type": option_type,
        "strike": 100000,
        "expiry": "2030-07-01",
        "exercise_schedule": {"style": "EUROPEAN", "dates": ["2030-07-01"]},
        "underlying_on_exercise": {"kind": "CASH_SETTLED_FUTURE", "ref": "SYN_FUTURE_001"},
        "averaging_schedule": {"dates": dates, "price_ref": "SYN_FUTURE_PRICE"},
        "fixing_weights": [0.5, 0.5],
        "averaging_kind": "ARITHMETIC",
        "missing_fixing_rule": "SUSPEND_VALUATION",
        "barrier_levels": {"lower": 80000, "upper": 120000, "unit": "CNY/tonne"},
        "monitoring_schedule": {
            "monitoring_kind": "DISCRETE",
            "times": ["2030-04-01T16:00:00+08:00",
                      "2030-07-01T16:00:00+08:00"],
            "price_source_ref": "SYN_FUTURE_PRICE",
            "boundary_equality_rule": "INCLUSIVE"},
        "monitoring_price_source": "SYN_FUTURE_PRICE",
        "boundary_equality_rule": "HIT_ON_EQUALITY",
        "rebate_and_payment_rule": {"rebate": 1000, "date": "2030-07-02"},
        "extremum_type": "MAXIMUM",
        "observation_schedule": {"monitoring_kind": "DISCRETE",
                                 "times": ["2030-04-01T16:00:00+08:00",
                                           "2030-07-01T16:00:00+08:00"],
                                 "price_source_ref": "SYN_FUTURE_PRICE",
                                 "boundary_equality_rule": "INCLUSIVE"},
        "observation_price_source": "SYN_FUTURE_PRICE",
        "payoff_extremum_rule": {"kind": "MAX_MINUS_STRIKE", "strike": 100000},
        "start_date": "2030-04-01",
        "strike_fixing_rule": {"kind": "PERCENT_OF_FIXING", "ratio": 1.0},
        "strike_reference_source": "SYN_FUTURE_PRICE",
        "post_start_exercise_rule": {"style": "EUROPEAN", "date": "2030-07-01"},
        "ladder_levels": [95000, 100000, 110000],
        "ladder_transition_rule": {"on_cross": "LOCK_HIGHER_LEVEL", "equality": "CROSS"},
        "locked_payoff_rule": {"lock_amounts": [0, 2000, 5000], "unit": "CNY/tonne"},
        "termination_rule": {"kind": "AT_EXPIRY", "date": "2030-07-01"},
        "participation_rate": 0.7,
        "payoff_segments": [{"from": 80000, "to": 120000, "slope": 0.7}],
        "payoff_floor_and_cap": {"floor": 0, "cap": 14000},
        "barrier_or_termination_rule": {"barrier": 120000, "on_hit": "TERMINATE"},
        "triggered_payment_rule": {"amount": 1000, "date": "2030-07-02"},
        "leg_terms": legs,
        "leg_sides": [x["side"] for x in legs],
        "leg_ratios": [x["ratio"] for x in legs],
        "common_strike": 100000,
        "common_expiry": "2030-07-01",
        "call_strike": 105000,
        "put_strike": 95000,
        "strikes": [x["strike"] for x in legs],
        "ordered_strikes": [90000, 100000, 110000],
        "typed_payoff_events": [{"on": "2030-07-01", "type": structure,
                                 "lower": 95000, "upper": 105000,
                                 "payment": 5000}],
        "event_order": ["FIXING", "TRIGGER_CHECK", "PAYOFF", "SETTLEMENT"],
        "all_underlying_refs": ["SYN_FUTURE_001", "SYN_FUTURE_002"],
        "weights_or_spread_direction": {"weights": [0.6, 0.4],
                                        "spread_direction": "FIRST_MINUS_SECOND"},
        "synchronous_fixings": {"dates": dates, "timezone": "+08:00"},
        "cross_currency_rule": "SAME_CNY_NO_FX",
        "periodic_quantity": {"dates": dates, "tonnes_per_date": 40},
        "quantity_multiplier": 2,
        "knockout_rule": {"price_at_or_above": 120000,
                           "effective": "AFTER_CURRENT_FIXING"},
        "target_rule": {"cumulative_cny": 1000000,
                        "stop": "AFTER_CURRENT_PAYMENT"},
        "daily_and_total_volume_bounds": {"daily_min": 0, "daily_max": 40,
                                          "total_min": 0, "total_max": 80},
        "nomination_schedule": {"dates": dates, "notice_days": 2},
        "operational_constraints": {"inventory_capacity": 100,
                                    "injection_limit": 40,
                                    "withdrawal_limit": 40,
                                    "loss_fraction": 0.01},
        "terminal_obligation": {"inventory_tonnes": 0, "date": "2030-07-01"},
        "penalty_rule": {"cny_per_tonne_shortfall": 1000},
    }
    if code == "COMMODITY_LINEAR":
        values["linear_structure"] = structure
        values["payment_schedule"] = {"dates": ["2030-04-02", "2030-07-02"],
                                      "fixed_price": 100000,
                                      "floating_index_ref": "SYN_FUTURE_PRICE",
                                      "basis_ref": "SYN_BASIS_PRICE"}
        if structure == "FORWARD":
            values["fixing_schedule"] = {"dates": ["2030-07-01"],
                                          "timezone": "+08:00"}
            values["delivery_schedule"] = {"dates": ["2030-07-01"],
                                            "unit": "tonne"}
            values["payment_schedule"]["dates"] = ["2030-07-02"]
            values["credit_charge_per_tonne"] = 100
        if structure == "FIXED_FLOATING_SWAP":
            values["credit_charge_per_tonne"] = 100
            values["period_price_refs"] = ["SYN_FUTURE_T1", "SYN_FUTURE_PRICE"]
            values["period_discount_refs"] = ["SYN_DISCOUNT_T1", "SYN_DISCOUNT_FACTOR"]
        if structure == "BASIS_SWAP":
            values["price_index"] = {"ref": "SYN_BASIS_PRICE", "fixing": "settlement"}
            values["payment_schedule"]["fixed_price"] = 1000
            values["credit_charge_per_tonne"] = 100
            values["period_price_refs"] = ["SYN_BASIS_T1", "SYN_BASIS_PRICE"]
            values["period_discount_refs"] = ["SYN_DISCOUNT_T1", "SYN_DISCOUNT_FACTOR"]
        if structure == "INDEX_SWAP":
            values["price_index"] = {"ref": "SYN_INDEX_T2", "fixing": "weighted_components"}
            values["payment_schedule"]["fixed_price"] = 99200
            values["credit_charge_per_tonne"] = 100
            values["period_price_refs"] = ["SYN_INDEX_T1", "SYN_INDEX_T2"]
            values["period_discount_refs"] = ["SYN_DISCOUNT_T1", "SYN_DISCOUNT_FACTOR"]
            values["index_definition"] = {
                "weights": [0.6, 0.4],
                "period_component_refs": [
                    ["SYN_FUTURE_T1", "SYN_SECOND_FUTURE_T1"],
                    ["SYN_FUTURE_PRICE", "SYN_SECOND_FUTURE"],
                ],
                "fixing_rule": "SAME_DATE_WEIGHTED_SUM",
            }
    if code == "VANILLA_OPTION":
        style = next((x for x in ("AMERICAN", "BERMUDAN") if x in structure),
                     "EUROPEAN")
        values["exercise_schedule"] = {"style": style,
            "dates": dates if style == "BERMUDAN" else ["2030-07-01"],
            "window": ["2030-01-02", "2030-07-01"] if style == "AMERICAN" else None}
        if structure in ("CAP", "FLOOR", "COLLAR", "COMMODITY_SWAPTION"):
            values["underlying_on_exercise"] = {
                "kind": "FIXED_FLOATING_SWAP" if structure == "COMMODITY_SWAPTION"
                        else "CASH_SETTLED_FUTURE", "ref": "SYN_FUTURE_001"}
            values["option_leg_terms"] = (
                [{"option_type": "CALL", "strike": 105000, "side": "LONG"},
                 {"option_type": "PUT", "strike": 95000, "side": "SHORT"}]
                if structure == "COLLAR" else [legs[0]])
    if code == "ASIAN_OPTION":
        values["averaging_kind"] = ("FLOATING_STRIKE" if "FLOATING" in structure
                                    else "FIXED_STRIKE")
    if code == "BARRIER_OPTION":
        values["barrier_mode"] = structure
    if code == "LOOKBACK_OPTION":
        values["payoff_extremum_rule"]["kind"] = (
            "FLOATING_STRIKE" if "FLOATING" in structure else "FIXED_STRIKE")
    if code == "MULTI_UNDERLYING_OPTION":
        values["multi_payoff_kind"] = structure
        if structure in ("COMMODITY_SPREAD", "CALENDAR_SPREAD"):
            values["strike"] = 2000
        if structure == "CALENDAR_SPREAD":
            values["calendar_fixing_indices"] = [0, 1]
    if code == "QUANTITY_OR_TERMINATION_OPTION":
        values["quantity_payoff_kind"] = structure
    if code == "OPERATIONAL_OPTIONALITY":
        values["operational_kind"] = structure
    return values


_MARKET = {
    "forward_curve": ("SYN_FUTURE_PRICE",),
    "basis_curve": ("SYN_BASIS_PRICE",),
    "discount_curve": ("SYN_DISCOUNT_FACTOR",),
    "transaction_cost": ("SYN_FEE_PER_LOT",),
    "option_quotes_or_vol_surface": ("SYN_OPTION_VOL", "SYN_OPTION_BID", "SYN_OPTION_ASK"),
    "volatility_inputs": ("SYN_OPTION_VOL",),
    "operational_costs": ("SYN_STORAGE_COST",),
    "location_forward_curves": ("SYN_FUTURE_PRICE", "SYN_LOCATION_FUTURE"),
    "all_forward_curves": ("SYN_FUTURE_PRICE", "SYN_SECOND_FUTURE"),
    "all_vol_surfaces": ("SYN_OPTION_VOL", "SYN_SECOND_VOL"),
    "joint_history_or_correlation": ("SYN_CORRELATION",),
}


def _market_refs(code: str, legs: list[dict]) -> dict:
    refs = dict(_MARKET)
    refs["all_leg_quotes"] = tuple(
        f"SYN_LEG_{i}_{side}" for i in range(1, len(legs) + 1)
        for side in ("BID", "ASK"))
    return refs


def _payoff(code: str, structure: str, legs: list[dict]) -> dict:
    """Use an explicit expression or an honest contract-state reference."""
    unit = "CNY/tonne"
    def node(op: str, **kwargs) -> dict:
        return {"op": op, "unit": unit, "currency": "CNY", **kwargs}
    def ref(quote: str) -> dict:
        return node("MARKET_REF", ref_id=quote)
    def constant(value: float) -> dict:
        return node("CONSTANT", value=value)
    def plain_option(kind: str, strike: float) -> dict:
        difference = (node("SUBTRACT", args=[constant(strike),
                      ref("SYN_FUTURE_PRICE")]) if kind == "PUT" else
                      node("SUBTRACT", args=[ref("SYN_FUTURE_PRICE"),
                      constant(strike)]))
        return node("POSITIVE_PART", args=[difference])
    combinations = {"STRADDLE", "STRANGLE", "STRIP", "STRAP",
                    "BUTTERFLY_SPREAD", "BULL_SPREAD", "BEAR_SPREAD"}
    if code in combinations:
        expression = node("ADD", args=[node("MULTIPLY", args=[
            constant(leg["ratio"] * (1 if leg["side"] == "LONG" else -1)),
            plain_option(leg["option_type"], leg["strike"])]) for leg in legs])
        kind = "EXPLICIT_OPTION_LEG_SUM"
    elif code == "COMMODITY_LINEAR":
        index = ("SYN_BASIS_PRICE" if structure == "BASIS_SWAP" else
                 "SYN_INDEX_T2" if structure == "INDEX_SWAP" else "SYN_FUTURE_PRICE")
        expression = node("SUBTRACT", args=[ref(index), constant(
            1000 if structure == "BASIS_SWAP" else
            99200 if structure == "INDEX_SWAP" else 100000)])
        kind = "EXPLICIT_LINEAR_SETTLEMENT_PER_TONNE"
    elif code == "VANILLA_OPTION" and structure in (
            "EUROPEAN_CALL", "EUROPEAN_PUT", "AMERICAN_CALL", "AMERICAN_PUT",
            "BERMUDAN_CALL", "BERMUDAN_PUT"):
        expression = plain_option("PUT" if "PUT" in structure else "CALL", 100000)
        kind = "EXPLICIT_VANILLA_EXERCISE_PAYOFF"
    elif code == "ASIAN_OPTION" and structure == "FIXED_STRIKE_AVERAGE":
        average = node("WEIGHTED_AVERAGE", weights=[0.5, 0.5], args=[
            node("FIXING_REF", ref_id="SYN_FIXING_2030_04"),
            node("FIXING_REF", ref_id="SYN_FIXING_2030_07")])
        expression = node("POSITIVE_PART", args=[node("SUBTRACT", args=[
            average, constant(100000)])])
        kind = "EXPLICIT_WEIGHTED_ASIAN_PAYOFF"
    elif code == "MULTI_UNDERLYING_OPTION" and structure in (
            "COMMODITY_SPREAD", "CALENDAR_SPREAD", "BASKET",
            "BEST_OF", "WORST_OF"):
        if structure == "BASKET":
            underlying = node("WEIGHTED_AVERAGE", weights=[0.6, 0.4], args=[
                ref("SYN_FUTURE_PRICE"), ref("SYN_SECOND_FUTURE")])
        elif structure == "BEST_OF":
            underlying = node("MAX", args=[ref("SYN_FUTURE_PRICE"),
                                           ref("SYN_SECOND_FUTURE")])
        elif structure == "WORST_OF":
            underlying = node("MIN", args=[ref("SYN_FUTURE_PRICE"),
                                           ref("SYN_SECOND_FUTURE")])
        elif structure == "CALENDAR_SPREAD":
            underlying = node("SUBTRACT", args=[
                node("FIXING_REF", ref_id="SYN_FUTURE_T1"),
                node("FIXING_REF", ref_id="SYN_SECOND_FUTURE")])
        else:
            underlying = node("SUBTRACT", args=[ref("SYN_FUTURE_PRICE"),
                                                  ref("SYN_SECOND_FUTURE")])
        expression = node("POSITIVE_PART", args=[node("SUBTRACT", args=[
            underlying, constant(2000 if structure in (
                "COMMODITY_SPREAD", "CALENDAR_SPREAD") else 100000)])])
        kind = ("EXPLICIT_MULTI_UNDERLYING_FIXING_PAYOFF"
                if structure == "CALENDAR_SPREAD" else
                "EXPLICIT_MULTI_UNDERLYING_EXPIRY_PAYOFF")
    else:
        expression = node("FIELD_REF", ref_id=f"SYN_PAYOFF_STATE_{structure}")
        kind = "CONTRACT_STATE_REFERENCE_REQUIRES_RUNTIME_MAPPING"
    return {
        "expression_kind": kind, "expression": expression,
        "result_unit": unit, "result_currency": "CNY", "rounding_rule": "NONE",
        "product_code": code, "structure_code": structure,
    }


def build_scenario(product: dict, structure: str) -> dict:
    code = product["product_code"]
    key = f"{code}__{structure}"
    fixture = build_enterprise_case()
    bundle = fixture["input_bundle"]
    case = fixture["risk_case_bundle"]
    term = bundle["terms_catalog"][0]
    if code == "COMMODITY_LINEAR" and structure == "FUTURE":
        future_template = bundle["terms_catalog"][-1]
        term["fields"] = copy.deepcopy(future_template["fields"])
        term["events"] = copy.deepcopy(future_template["events"])
    term_id = f"SYN_TERM_{key}"
    bundle["bundle_id"] = f"SYN_INPUT_{key}"
    fixture["manifest"].update({
        "scenario_id": key, "product_matrix_version": _matrix()["matrix_version"],
        "product_code": code, "structure": structure,
        "scope": "single_enterprise_product_structure_data_gate_only",
        "base_fixture_ref": "单企业业务基线.json", "generator_version": "5",
    })
    bundle["source_refs"][0]["location"] = "仿真数据/all_products.py"
    bundle["source_refs"][0]["version"] = "5"
    old_term_id = term["term_id"]
    term["term_id"] = term_id
    if code == "COMMODITY_LINEAR" and structure == "FUTURE":
        for event in term["events"]:
            event["event_id"] = event["event_id"].replace(
                future_template["term_id"], term_id)
            event["depends_on_event_ids"] = [
                item.replace(future_template["term_id"], term_id)
                for item in event["depends_on_event_ids"]]
    term["product_code"] = code
    term["feature_ids"] = [structure]
    term["term_version"] = "SYNTHETIC_1"
    term["fields"]["notional_schedule"] = _field(_schedule(40), "OBJECT", "tonne")
    values = _terms(code, structure)
    legs = values["leg_terms"]
    if code == "COMMODITY_LINEAR" and structure == "FORWARD":
        term["fields"]["credit_charge_per_tonne"] = _field(
            values["credit_charge_per_tonne"], "NUMBER", "CNY/tonne", "CNY")
    if code == "COMMODITY_LINEAR" and structure in ("FIXED_FLOATING_SWAP", "BASIS_SWAP", "INDEX_SWAP"):
        term["fields"]["notional_schedule"] = _field({
            "schedule_kind": "TWO_PERIOD",
            "rows": [
                {"period_start": "2030-01-01", "period_end": "2030-04-01",
                 "quantity": 20, "unit": "tonne", "status": "SYNTHETIC"},
                {"period_start": "2030-04-01", "period_end": "2030-07-01",
                 "quantity": 20, "unit": "tonne", "status": "SYNTHETIC"},
            ],
        }, "OBJECT", "tonne")
        additional_fields = [
            ("credit_charge_per_tonne", values["credit_charge_per_tonne"]),
            ("position_side", "RECEIVE_FIRST"),
            ("period_price_refs", values["period_price_refs"]),
            ("period_discount_refs", values["period_discount_refs"]),
        ]
        if structure == "INDEX_SWAP":
            additional_fields.append(("index_definition", values["index_definition"]))
        for name, value in additional_fields:
            term["fields"][name] = _field(
                value, "NUMBER" if isinstance(value, (int, float)) else
                "STRING" if isinstance(value, str) else
                "ARRAY" if isinstance(value, list) else "OBJECT",
                "CNY/tonne" if name == "credit_charge_per_tonne" else None,
                "CNY" if name == "credit_charge_per_tonne" else None)
    for name in product["required_term_fields"]:
        value = values[name]
        term["fields"][name] = _field(value,
            "NUMBER" if isinstance(value, (int, float)) else
            "STRING" if isinstance(value, str) else
            "ARRAY" if isinstance(value, list) else "OBJECT")
    for name in ("linear_structure", "option_leg_terms", "barrier_mode",
                 "multi_payoff_kind", "quantity_payoff_kind", "operational_kind"):
        if name in values:
            value = values[name]
            term["fields"][name] = _field(value,
                "STRING" if isinstance(value, str) else
                "ARRAY" if isinstance(value, list) else "OBJECT")
    term["fields"]["payoff_definition"] = _field(
        _payoff(code, structure, values["leg_terms"]),
        "OBJECT", "CNY/tonne", "CNY")
    if term["fields"]["payoff_definition"]["value"]["expression_kind"].startswith(
            "CONTRACT_STATE_REFERENCE"):
        term["fields"]["payoff_state_definition"] = _field({
            "state_ref": f"SYN_PAYOFF_STATE_{structure}",
            "product_code": code, "structure_code": structure,
            "contract_terms": {name: values[name]
                               for name in product["required_term_fields"]},
            "runtime_mapping_status": "NOT_CONNECTED",
        }, "OBJECT")
    if code == "MULTI_UNDERLYING_OPTION":
        term["underlying_refs"] = values["all_underlying_refs"]
        term["fields"]["strike"] = _field(
            values["strike"], "NUMBER", "CNY/tonne", "CNY")
        if structure == "CALENDAR_SPREAD":
            term["fields"]["calendar_fixing_indices"] = _field(
                values["calendar_fixing_indices"], "ARRAY")
    if code == "VANILLA_OPTION" and structure.startswith(("AMERICAN_", "BERMUDAN_")):
        style = "AMERICAN" if structure.startswith("AMERICAN_") else "BERMUDAN"
        rule = term["fields"]["exercise_rule"]["value"]
        rule["style"] = style
        if style == "BERMUDAN":
            dates_for_exercise = ["2030-04-01", "2030-07-01"]
        else:
            current, last = date(2030, 1, 2), date(2030, 7, 1)
            dates_for_exercise = []
            while current <= last:
                if current.weekday() < 5:
                    dates_for_exercise.append(current.isoformat())
                current += timedelta(days=1)
        rule["exercise_times"] = [day + "T16:00:00+08:00"
                                  for day in dates_for_exercise]
        term["fields"]["exercise_observation_rule"] = _field({
            "price_ref": "SYN_FUTURE_PRICE",
            "calendar": "MON_FRI_SYNTHETIC",
            "first": dates_for_exercise[0],
            "last": dates_for_exercise[-1],
        }, "OBJECT")
        term["fields"]["observation_schedule"] = _field({
            "monitoring_kind": "DISCRETE",
            "times": rule["exercise_times"],
            "price_source_ref": "SYN_FUTURE_PRICE",
            "boundary_equality_rule": "INCLUSIVE",
        }, "OBJECT")
        term["fields"]["payment_schedule"] = _field({
            "payment_rule": "NEXT_BUSINESS_DAY_AFTER_EXERCISE",
            "dates": [] if style == "AMERICAN" else
                     ["2030-04-02", "2030-07-02"],
        }, "OBJECT")
        term["fields"]["settlement_rule"]["value"]["timing"] = (
            "NEXT_BUSINESS_DAY_AFTER_EXERCISE")
    if code in ("COMMODITY_LINEAR", "OPERATIONAL_OPTIONALITY"):
        term["fields"]["premium_and_fees"] = _field({
            "premium": 0, "fee_quote_ref": "SYN_FEE_PER_LOT",
            "zero_premium_reason": "LINEAR_OR_OPERATIONAL_TEST_STRUCTURE"}, "OBJECT")
    if code in {"STRADDLE", "STRANGLE", "STRIP", "STRAP",
                "BUTTERFLY_SPREAD", "BULL_SPREAD", "BEAR_SPREAD"}:
        term["fields"]["premium_and_fees"] = _field({
            "premium_derivation": "SUM_EXECUTABLE_LEG_QUOTES",
            "leg_quote_refs": [
                {"leg_number": i,
                 "bid_quote_ref": f"SYN_LEG_{i}_BID",
                 "ask_quote_ref": f"SYN_LEG_{i}_ASK"}
                for i in range(1, len(legs) + 1)],
            "fee_application": "PER_LEG_LOT",
            "fee_quote_ref": "SYN_COMBO_FEE_PER_LEG_LOT",
        }, "OBJECT")
    if code == "VANILLA_OPTION" and structure in ("EUROPEAN_PUT", "AMERICAN_PUT",
                                                   "BERMUDAN_PUT", "FLOOR"):
        term["fields"]["option_type"] = _field("PUT", "STRING")
    if (code != "VANILLA_OPTION" or structure not in ("EUROPEAN_CALL", "EUROPEAN_PUT")) and not (
            code == "COMMODITY_LINEAR" and structure == "FUTURE"):
        term["venue_type"] = "OTC"
        context = bundle["contracting_contexts"][0]
        context["venue_type"] = "OTC"
        context["counterparty_id"] = "SYNTHETIC_COUNTERPARTY_001"
        context["fields"]["counterparty"] = _field(
            "SYNTHETIC_COUNTERPARTY_001", "STRING")
        context["fields"]["confirmation_template"] = _field(
            "SYNTHETIC_OTC_CONFIRMATION_V1", "STRING")
        context["fields"]["collateral_rule"] = _field({
            "margin_rate_ref": "SYN_MARGIN_RATE", "threshold_cny": 0}, "OBJECT")
    bundle["enterprise_constraints"]["allowed_and_prohibited_products"] = _field(
        {"allowed": [code], "prohibited": []}, "OBJECT")
    bundle["enterprise_constraints"]["approval_rule"] = _field({
        "status": "TEST_APPROVED_SIMULATION_ONLY", "allowed_product": code}, "OBJECT")

    market = _market_refs(code, legs)
    if code in {"STRADDLE", "STRANGLE", "STRIP", "STRAP",
                "BUTTERFLY_SPREAD", "BULL_SPREAD", "BEAR_SPREAD"}:
        market["transaction_cost"] = ("SYN_COMBO_FEE_PER_LEG_LOT",)
    if code == "COMMODITY_LINEAR" and structure in ("FIXED_FLOATING_SWAP", "BASIS_SWAP", "INDEX_SWAP"):
        if structure == "FIXED_FLOATING_SWAP":
            market["forward_curve"] = ("SYN_FUTURE_T1", "SYN_FUTURE_PRICE")
        elif structure == "BASIS_SWAP":
            market["basis_curve"] = ("SYN_BASIS_T1", "SYN_BASIS_PRICE")
        else:
            market["forward_curve"] = (
                "SYN_INDEX_T1", "SYN_INDEX_T2", "SYN_FUTURE_T1",
                "SYN_FUTURE_PRICE", "SYN_SECOND_FUTURE_T1", "SYN_SECOND_FUTURE")
        market["discount_curve"] = ("SYN_DISCOUNT_T1", "SYN_DISCOUNT_FACTOR")
    if code == "MULTI_UNDERLYING_OPTION" and structure == "CALENDAR_SPREAD":
        market["all_forward_curves"] = (
            "SYN_FUTURE_T1", "SYN_FUTURE_PRICE", "SYN_SECOND_FUTURE")
    refs = {name: list(market[name]) for name in product["required_market_fields"]}
    fixture["scenario_market_refs"] = refs
    quotes = bundle["market_snapshots"][0]["quotes"]
    existing = {q["quote_id"] for q in quotes}
    if code in {"STRADDLE", "STRANGLE", "STRIP", "STRAP",
                "BUTTERFLY_SPREAD", "BULL_SPREAD", "BEAR_SPREAD"}:
        fee_quote_id = "SYN_COMBO_FEE_PER_LEG_LOT"
        if fee_quote_id not in existing:
            quotes.append(_quote(fee_quote_id, term_id, 5, "CNY/lot",
                                 "PRICE", "EXECUTION_FEE"))
            existing.add(fee_quote_id)
    extra = {
        "SYN_STORAGE_COST": ("SYN_STORAGE_001", 200, "CNY/tonne", "STORAGE_COST"),
        "SYN_LOCATION_FUTURE": ("SYN_LOCATION_002", 102000, "CNY/tonne", "SETTLEMENT"),
        "SYN_SECOND_FUTURE": ("SYN_FUTURE_002", 98000, "CNY/tonne", "SETTLEMENT"),
        "SYN_SECOND_VOL": ("SYN_OPTION_002", 0.25, "annual_fraction", "IMPLIED"),
        "SYN_CORRELATION": ("SYN_PAIR_001", 0.4, "fraction", "CORRELATION"),
        "SYN_FUTURE_T1": ("SYN_FUTURE_001", 100000, "CNY/tonne", "SETTLEMENT"),
        "SYN_DISCOUNT_T1": ("SYN_CNY_DISCOUNT_APR", 0.99, "fraction", "DISCOUNT_FACTOR"),
        "SYN_BASIS_T1": ("SYN_BASIS_APR_001", 1000, "CNY/tonne", "BASIS"),
        "SYN_SECOND_FUTURE_T1": ("SYN_FUTURE_002_APR", 98000, "CNY/tonne", "SETTLEMENT"),
        "SYN_INDEX_T1": ("SYN_WEIGHTED_INDEX_APR", 99200, "CNY/tonne", "INDEX"),
        "SYN_INDEX_T2": ("SYN_WEIGHTED_INDEX_JUL", 99200, "CNY/tonne", "INDEX"),
        "SYN_COMBO_FEE_PER_LEG_LOT": (
            term_id, 5, "CNY/lot", "EXECUTION_FEE"),
    }
    for ids in refs.values():
        for quote_id in ids:
            if quote_id in existing:
                continue
            if quote_id.startswith("SYN_LEG_"):
                number = int(quote_id.split("_")[2])
                leg = legs[number - 1]
                side = quote_id.rsplit("_", 1)[1]
                quote = _quote(quote_id, f"{term_id}_LEG_{number}",
                               5000 + 100 * number + (100 if side == "ASK" else -100),
                               "CNY/tonne", "PRICE", "PREMIUM")
                quote["quote_kind"] = f"EXECUTABLE_{side}"
                quote["fields"]["bid_ask_side"]["value"] = side
                quote["fields"]["quoted_quantity"]["value"] = 100
                quote["fields"]["quote_convention"]["value"].update({
                    "strike": leg["strike"], "option_type": leg["option_type"],
                    "bid_ask_side": side})
            else:
                instrument, number, unit, basis = extra[quote_id]
                quote = _quote(quote_id, instrument, number, unit, "PRICE", basis)
                if quote_id == "SYN_FUTURE_T1":
                    quote["fields"]["quote_convention"]["value"].update({
                        "tenor_or_expiry": "2030-04-01",
                        "delivery_period": "2030-04",
                    })
            quotes.append(quote)
            existing.add(quote_id)
    if code == "VANILLA_OPTION":
        for quote in quotes:
            if quote["quote_id"] in {"SYN_OPTION_BID", "SYN_OPTION_ASK", "SYN_OPTION_VOL"}:
                convention = quote["fields"]["quote_convention"]["value"]
                convention["instrument_ref"] = term_id
                convention["option_type"] = values["option_type"]
                convention["exercise_style"] = values["exercise_schedule"]["style"]
    if code == "MULTI_UNDERLYING_OPTION":
        for quote in quotes:
            if quote["quote_id"] in {"SYN_OPTION_BID", "SYN_OPTION_ASK",
                                      "SYN_OPTION_VOL", "SYN_SECOND_VOL"}:
                convention = quote["fields"]["quote_convention"]["value"]
                convention.update({
                    "instrument_ref": term_id,
                    "option_type": values["option_type"],
                    "structure": structure,
                    "strike": values["strike"],
                    "exercise_style": "EUROPEAN",
                })
                if quote["quote_id"] in {"SYN_OPTION_VOL", "SYN_SECOND_VOL"}:
                    convention["volatility_model"] = "LOGNORMAL"
            elif quote["quote_id"] == "SYN_FEE_PER_LOT":
                quote["fields"]["quote_convention"]["value"]["instrument_ref"] = term_id
    if code == "MULTI_UNDERLYING_OPTION":
        bundle["history_sets"].append(_history(
            "SYN_SECOND_FUTURE_HISTORY", (88000, 92000, 96000, 99000, 98000),
            "CNY/tonne", "SYN_FUTURE_002"))
    bundle["reference_ids"] = sorted((set(bundle["reference_ids"]) - {old_term_id}) |
        {term_id} | {q["quote_id"] for q in quotes} |
        {h["history_set_id"] for h in bundle["history_sets"]})
    bundle["input_hash"] = _digest(bundle)
    fixture["scenario_set"]["base_input_hash"] = bundle["input_hash"]
    fixture["scenario_set"]["input_hash"] = _digest(fixture["scenario_set"])
    return fixture


def build_all_scenarios() -> dict[str, dict]:
    return {f"{p['product_code']}__{s}": build_scenario(p, s)
            for p in _matrix()["products"] for s in p["structures"]}


def audit_scenario(fixture: dict) -> dict:
    matrix = _matrix()
    manifest = fixture.get("manifest", {})
    code = manifest.get("product_code")
    structure = manifest.get("structure")
    product = next((p for p in matrix["products"] if p["product_code"] == code), None)
    bundle = fixture.get("input_bundle", {})
    term = (bundle.get("terms_catalog") or [{}])[0]
    fields = term.get("fields", {})
    issues = []
    if (manifest.get("classification") != "SYNTHETIC_TEST_ONLY" or
            manifest.get("product_matrix_version") != matrix["matrix_version"]):
        issues.append("MANIFEST_INVALID")
    if product is None or structure not in product["structures"] or term.get("product_code") != code:
        issues.append("PRODUCT_MATRIX_MISMATCH")
    if bundle.get("input_hash") != _digest(bundle):
        issues.append("INPUT_HASH_MISMATCH")
    case = fixture.get("risk_case_bundle", {})
    if (case.get("bundle_id") != bundle.get("case_bundle_id") or
            case.get("generation_id") != bundle.get("generation_id") or
            case.get("company_id") != bundle.get("company_id")):
        issues.append("CASE_IDENTITY_MISMATCH")
    if product:
        for name in product["required_term_fields"] + matrix["global_required_term_fields"]:
            claim = fields.get(name, {})
            if (name == "exercise_rule" and code in
                    {"COMMODITY_LINEAR", "OPERATIONAL_OPTIONALITY"} and
                    claim.get("field_status") == "NOT_APPLICABLE"):
                continue
            if claim.get("value") is None or claim.get("field_status") == "UNKNOWN":
                issues.append("REQUIRED_TERM_UNKNOWN")
                break
        required = set(product["required_market_fields"])
        market_refs = fixture.get("scenario_market_refs", {})
        quote_ids = {q.get("quote_id") for snapshot in bundle.get("market_snapshots", [])
                     for q in snapshot.get("quotes", [])}
        if set(market_refs) != required or any(
                not ids or not set(ids) <= quote_ids for ids in market_refs.values()):
            issues.append("REQUIRED_MARKET_REF_MISSING")
        payoff = fields.get("payoff_definition", {}).get("value", {})
        if (not isinstance(payoff, dict) or payoff.get("product_code") != code or
                payoff.get("structure_code") != structure):
            issues.append("PAYOFF_STRUCTURE_MISMATCH")
    if code == "MULTI_UNDERLYING_OPTION" and len(term.get("underlying_refs", [])) != 2:
        issues.append("MULTI_UNDERLYING_MISSING")
    if code in ("STRADDLE", "STRANGLE", "STRIP", "STRAP",
                "BUTTERFLY_SPREAD", "BULL_SPREAD", "BEAR_SPREAD"):
        legs = fields.get("leg_terms", {}).get("value")
        if not isinstance(legs, list) or len(legs) < 2:
            issues.append("COMBINATION_LEGS_MISSING")
    try:
        accepted = accept_input_bundle(validation_projection(fixture))
        if not accepted.accepted:
            issues.extend(accepted.codes)
    except (TypeError, KeyError, ValueError):
        issues.append("INPUT_PROJECTION_INVALID")
    pricing_blockers = ["TERM_TO_MODEL_ADAPTER_NOT_CONNECTED",
                        "INDEPENDENT_NUMERICAL_BENCHMARK_NOT_CONNECTED",
                        "FORMAL_RISK_CASE_NOT_AVAILABLE"]
    if product and any("curve" in name or "surface" in name
                       for name in product["required_market_fields"]):
        pricing_blockers.append("FULL_CURVE_OR_SURFACE_INPUTS_NOT_PROVIDED")
    if code == "MULTI_UNDERLYING_OPTION":
        pricing_blockers.append("CORRELATION_MATRIX_NOT_CALIBRATED")
    if code in ("STRADDLE", "STRANGLE", "STRIP", "STRAP",
                "BUTTERFLY_SPREAD", "BULL_SPREAD", "BEAR_SPREAD"):
        pricing_blockers.append("SIMULTANEOUS_LEG_EXECUTION_NOT_VERIFIED")
    return {
        "product_code": code, "structure": structure,
        "status": "STRUCTURAL_FIXTURE_READY" if not issues else "DATA_NOT_READY",
        "issues": sorted(set(issues)),
        "product_support_status": product["support_status"] if product else None,
        "pricing_input_ready": False,
        "pricing_blockers": pricing_blockers,
        "runtime_validation": "NOT_CONNECTED",
    }


def build_negative_scenarios() -> dict[str, dict]:
    negatives = {}
    for product in _matrix()["products"]:
        code = product["product_code"]
        for structure in product["structures"]:
            fixture = build_scenario(product, structure)
            field = fixture["input_bundle"]["terms_catalog"][0]["fields"][
                product["required_term_fields"][0]]
            field["value"] = None
            field["field_status"] = "UNKNOWN"
            fixture["manifest"]["variant"] = "MISSING_REQUIRED_TERM"
            fixture["input_bundle"]["input_hash"] = _digest(fixture["input_bundle"])
            fixture["scenario_set"]["base_input_hash"] = fixture["input_bundle"]["input_hash"]
            fixture["scenario_set"]["input_hash"] = _digest(fixture["scenario_set"])
            negatives[f"{code}__{structure}"] = fixture
    return negatives


def main() -> None:
    inputs = HERE / "全产品输入"
    negatives_dir = HERE / "全产品反例输入"
    inputs.mkdir(exist_ok=True)
    negatives_dir.mkdir(exist_ok=True)
    reports = {}
    for key, fixture in build_all_scenarios().items():
        (inputs / f"{key}.json").write_text(
            json.dumps(fixture, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        reports[key] = audit_scenario(fixture)
    negative_reports = {}
    for key, fixture in build_negative_scenarios().items():
        (negatives_dir / f"{key}.json").write_text(
            json.dumps(fixture, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        negative_reports[key] = audit_scenario(fixture)
    report = {
        "matrix_version": _matrix()["matrix_version"],
        "catalog_product_codes": len(_matrix()["products"]),
        "structure_cases": len(reports),
        "structural_fixtures_ready": sum(r["status"] == "STRUCTURAL_FIXTURE_READY"
                                         for r in reports.values()),
        "negative_cases": len(negative_reports),
        "negative_blocked": sum(r["status"] == "DATA_NOT_READY"
                                for r in negative_reports.values()),
        "product_support_status": "PLANNED",
        "runtime_validation": "NOT_CONNECTED",
        "cases": reports, "negative_results": negative_reports,
    }
    (HERE / "全产品核验.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items()
                      if k not in ("cases", "negative_results")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
