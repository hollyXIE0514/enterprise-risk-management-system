"""Generate four shareable, fictional periodic vanilla data fixtures and oracles.

This is a data generator only. It never invokes Derivative pricing or changes the
existing product fixtures. Numeric answers below follow cashflow identities.
"""

from __future__ import annotations

import json
from pathlib import Path

from all_products import _matrix, audit_scenario, build_scenario
from simulate import _digest, _field, _quote


HERE = Path(__file__).resolve().parent
STRUCTURES = ("CAP", "FLOOR", "COLLAR", "COMMODITY_SWAPTION")
DATES = ("2030-04-01", "2030-07-01")
PAYS = ("2030-04-02", "2030-07-02")
QTY = (20, 20)
FORWARDS = (110000, 90000)
DISCOUNTS = (0.99, 0.97)
PATHS = {"BASE": (100000, 100000), "UP": (110000, 120000),
         "DOWN": (90000, 80000)}
EXERCISE_FORWARDS = {"BASE": (110000, 90000),
                     "UP": (120000, 130000), "DOWN": (90000, 80000)}


def _quote_row(ref: str, instrument: str, value: float, unit: str,
               date: str, *, side: str = "NONE", option_type: str | None = None,
               strike: int | None = None) -> dict:
    basis = "PREMIUM" if side != "NONE" else (
        "IMPLIED" if unit == "annual_fraction" else
        "DISCOUNT_FACTOR" if unit == "fraction" else "FORWARD")
    kind = "VOLATILITY" if unit == "annual_fraction" else "PRICE"
    row = _quote(ref, instrument, value, unit, kind, basis)
    fields = row["fields"]
    row["quote_kind"] = f"EXECUTABLE_{side}" if side != "NONE" else "INDICATIVE"
    fields["bid_ask_side"] = _field(side, "STRING")
    fields["quoted_quantity"] = _field(40 if side != "NONE" else 0,
                                       "NUMBER", "lot")
    fields["market_state"] = _field("SYNTHETIC_OPEN" if side != "NONE"
                                   else "TEST_ONLY", "STRING")
    convention = fields["quote_convention"]["value"]
    convention.update({"tenor_or_expiry": date, "delivery_period": date[:7],
                       "bid_ask_side": side, "strike": strike,
                       "option_type": option_type,
                       "exercise_style": "EUROPEAN"})
    if kind == "VOLATILITY":
        convention["volatility_model"] = "LOGNORMAL"
    fields["delivery_period"] = _field(date[:7], "STRING")
    return row


def _legs(structure: str) -> list[dict]:
    if structure == "COLLAR":
        return [{"side": "LONG", "option_type": "CALL", "strike": 105000,
                 "ratio": 1, "expiry": "2030-07-01"},
                {"side": "SHORT", "option_type": "PUT", "strike": 95000,
                 "ratio": 1, "expiry": "2030-07-01"}]
    return [{"side": "LONG",
             "option_type": "PUT" if structure == "FLOOR" else "CALL",
             "strike": 100000, "ratio": 1,
             "expiry": "2030-01-01" if structure == "COMMODITY_SWAPTION"
             else "2030-07-01"}]


def _period_rows(structure: str) -> list[dict]:
    rows = []
    for i, (fix, pay, qty) in enumerate(zip(DATES, PAYS, QTY), 1):
        prefix = f"SYN_VANILLA_{structure}_T{i}"
        rows.append({
            "period_id": f"T{i}", "period_start": "2030-01-01" if i == 1
            else DATES[0], "period_end": fix, "fixing_date": fix,
            "payment_date": pay, "quantity": qty, "unit": "tonne",
            "forward_ref": prefix + "_FWD", "discount_ref": prefix + "_DF",
            "volatility_ref": prefix + "_VOL",
            "scenario_fixing_ref": "future_path_cny_per_tonne",
            "scenario_index": i - 1,
        })
    return rows


def _premium_quotes(structure: str, term_id: str) -> tuple[list[dict], list[dict]]:
    legs = _legs(structure)
    levels = ({"CAP": [(4800, 5000)], "FLOOR": [(4800, 5000)],
               "COLLAR": [(2400, 2600), (2300, 2500)],
               "COMMODITY_SWAPTION": [(80, 120)]})[structure]
    quotes, refs = [], []
    for i, (leg, (bid, ask)) in enumerate(zip(legs, levels), 1):
        ids = {}
        for side, price in (("BID", bid), ("ASK", ask)):
            ref = f"SYN_VANILLA_{structure}_LEG{i}_{side}"
            quotes.append(_quote_row(ref, term_id, price, "CNY/tonne",
                                     "2030-01-01" if structure ==
                                     "COMMODITY_SWAPTION" else "2030-07-01",
                                     side=side,
                                     option_type=leg["option_type"],
                                     strike=leg["strike"]))
            ids[side.lower() + "_ref"] = ref
        refs.append({"leg_number": i, **ids})
    return quotes, refs


def build(structure: str) -> tuple[dict, dict]:
    if structure not in STRUCTURES:
        raise ValueError("unknown periodic vanilla structure")
    product = next(p for p in _matrix()["products"]
                   if p["product_code"] == "VANILLA_OPTION")
    fixture = build_scenario(product, structure)
    raw = fixture["input_bundle"]
    base_hash = raw["input_hash"]
    term = raw["terms_catalog"][0]
    fields = term["fields"]
    rows = _period_rows(structure)
    legs = _legs(structure)
    swaption = structure == "COMMODITY_SWAPTION"
    fields["notional_schedule"] = _field({
        "schedule_kind": "TWO_PERIOD", "rows": [
            {"period_start": r["period_start"], "period_end": r["period_end"],
             "quantity": r["quantity"], "unit": "tonne", "status": "SYNTHETIC"}
            for r in rows]}, "OBJECT", "tonne")
    fields["period_terms"] = _field(rows, "ARRAY")
    fields["option_leg_terms"] = _field(legs, "ARRAY")
    fields["exercise_schedule"] = _field({
        "style": "SINGLE_EUROPEAN" if swaption else "PERIODIC_EUROPEAN",
        "dates": ["2030-01-01"] if swaption else list(DATES),
        "window": None}, "OBJECT")
    fields["exercise_rule"] = _field({
        "style": "EUROPEAN", "exercise_times": ["2030-01-01T16:00:00+08:00"]
        if swaption else [d + "T16:00:00+08:00" for d in DATES],
        "deadline": "2030-01-01T16:00:00+08:00" if swaption else
        "2030-07-01T16:00:00+08:00",
        "exercise_quantity_rule": "WHOLE_UNDERLYING_SWAP" if swaption
        else "INDEPENDENT_PERIOD_QUANTITY",
        "resulting_position_ref": term["term_id"] + "_UNDERLYING_SWAP"
        if swaption else "CASH_SETTLED_CAPLET_OR_FLOORLET"}, "OBJECT")
    fields["payment_schedule"] = _field({"dates": list(PAYS),
        "payment_rule": "EACH_PERIOD_AFTER_FIXING"}, "OBJECT")
    fields["fixing_rule"] = _field({"dates": list(DATES),
        "price_refs": [r["forward_ref"] for r in rows],
        "scenario_fixings": "future_path_cny_per_tonne",
        "timezone": "+08:00"}, "OBJECT")
    fields["settlement_rule"] = _field({"kind": "CASH", "currency": "CNY",
        "settlement_price_refs": [r["forward_ref"] for r in rows],
        "timing": "EACH_PERIOD_PAYMENT_DATE"}, "OBJECT")
    fields["underlying_on_exercise"] = _field({
        "kind": "RECEIVE_FLOAT_PAY_FIXED_COMMODITY_SWAP" if swaption
        else "CASH_SETTLED_PERIODIC_OPTION",
        "ref": term["term_id"] + "_UNDERLYING_SWAP" if swaption
        else "SYN_FUTURE_001",
        "all_or_none": swaption,
        "swap_fixed_price": 100000 if swaption else None,
        "swap_periods": rows if swaption else None}, "OBJECT")
    fields["option_type"] = _field("CALL_PUT" if structure == "COLLAR"
                                   else "PUT" if structure == "FLOOR"
                                   else "CALL", "STRING")
    fields["strike"] = _field(100000, "NUMBER", "CNY/tonne", "CNY")
    if swaption:
        fields["expiry"] = _field("2030-01-01", "STRING")
        fields["time_to_expiry"] = _field(7 / (24 * 365), "NUMBER", "year")
    fields["premium_and_fees"] = _field({
        "premium_derivation": "EXECUTABLE_LEG_SIDES",
        "premium_payment_date": "2030-01-02",
        "fee_quote_ref": "SYN_FEE_PER_LOT",
        "fee_application": "PER_LEG_LOT",
        "theoretical_price_is_not_market_quote": True,
    }, "OBJECT")
    quotes = raw["market_snapshots"][0]["quotes"]
    for i, row in enumerate(rows):
        prefix = f"SYN_VANILLA_{structure}_T{i+1}"
        quotes.extend((
            _quote_row(row["forward_ref"], "SYN_FUTURE_001", FORWARDS[i],
                       "CNY/tonne", row["fixing_date"]),
            _quote_row(row["discount_ref"], "SYN_CNY_DISCOUNT", DISCOUNTS[i],
                       "fraction", row["payment_date"]),
            _quote_row(row["volatility_ref"], term["term_id"], 0.0,
                       "annual_fraction", row["fixing_date"]),
        ))
    premium_quotes, premium_refs = _premium_quotes(structure, term["term_id"])
    quotes.extend(premium_quotes)
    fields["premium_and_fees"]["value"]["leg_quote_refs"] = premium_refs
    fields["payoff_state_definition"]["value"].update({
        "contract_terms": {"period_terms": rows, "legs": legs,
                           "exercise_rule": fields["exercise_rule"]["value"],
                           "underlying_on_exercise": fields[
                               "underlying_on_exercise"]["value"]},
        "runtime_mapping_status": "NOT_CONNECTED"})
    raw["reference_ids"] = sorted(set(raw["reference_ids"]) |
                                  {q["quote_id"] for q in quotes})
    raw["input_hash"] = _digest(raw)
    fixture["scenario_set"]["base_input_hash"] = raw["input_hash"]
    for scenario in fixture["scenario_set"]["scenarios"]:
        if swaption:
            scenario["exercise_forward_curve_at_2030_01_01"] = list(
                EXERCISE_FORWARDS[scenario["scenario_id"]])
            scenario["exercise_information_time"] = "2030-01-01T16:00:00+08:00"
    fixture["scenario_set"]["input_hash"] = _digest(fixture["scenario_set"])
    fixture["classification"] = "SYNTHETIC_TEST_ONLY"
    fixture["company_id"] = raw["company_id"]
    fixture["generation_id"] = raw["generation_id"]
    fixture["product_code"] = "VANILLA_OPTION"
    fixture["structure"] = structure
    fixture["base_input_hash"] = base_hash
    fixture["scenario_set_id"] = fixture["scenario_set"]["scenario_set_id"]
    fixture["supplement_scope"] = "SHAREABLE_SYNTHETIC_DATA_ONLY"
    fixture["period_market_refs"] = [{k: row[k] for k in (
        "period_id", "forward_ref", "discount_ref", "volatility_ref")}
        for row in rows]
    fixture["valuation_status"] = "PLANNED_TEST_BOUNDARY_ONLY"
    fixture["pricing_route_status"] = "NOT_CONNECTED"
    result = independent_answer(structure, fixture)
    if audit_scenario(fixture)["status"] != "STRUCTURAL_FIXTURE_READY":
        raise AssertionError(audit_scenario(fixture))
    return fixture, result


def independent_answer(structure: str, fixture: dict) -> dict:
    """Cashflow identities from frozen assumptions, without a pricing import."""
    legs = _legs(structure)
    quote_levels = {"CAP": (5000,), "FLOOR": (5000,),
                    "COLLAR": (2600, 2300), "COMMODITY_SWAPTION": (120,)}
    paid_per_tonne = sum((price if leg["side"] == "LONG" else -price)
                         for leg, price in zip(legs, quote_levels[structure]))
    premium = 40 * paid_per_tonne
    fee = 5 * 40 * len(legs)
    scenario_cashflows = {}
    for scenario_id, prices in PATHS.items():
        if structure == "COMMODITY_SWAPTION":
            at_exercise = EXERCISE_FORWARDS[scenario_id]
            exercise_pv = sum(q * d * (f - 100000) for q, d, f in
                              zip(QTY, DISCOUNTS, at_exercise))
            exercise = exercise_pv > 0
            cashflows = [q * (price - 100000) if exercise else 0
                         for q, price in zip(QTY, prices)]
        else:
            exercise_pv = None
            exercise = None
            cashflows = [q * sum((max(price - leg["strike"], 0)
                if leg["option_type"] == "CALL" else
                max(leg["strike"] - price, 0)) *
                (1 if leg["side"] == "LONG" else -1)
                for leg in legs) for q, price in zip(QTY, prices)]
        scenario_cashflows[scenario_id] = {
            "fixing_prices_cny_per_tonne": list(prices),
            "exercise_decision": exercise,
            "exercise_net_swap_pv_cny": exercise_pv,
            "payment_cashflows_cny": cashflows,
            "gross_cashflow_cny": sum(cashflows),
            "premium_cny": premium, "fee_cny": fee,
            "net_after_premium_and_fee_cny": sum(cashflows) - premium - fee,
        }
    # Each zero-volatility reference is a discounted deterministic intrinsic
    # cashflow. Swaption exercise is all-or-none on the whole swap PV.
    if structure == "COMMODITY_SWAPTION":
        benchmark = max(sum(q * d * (f - 100000) for q, d, f in
                            zip(QTY, DISCOUNTS, FORWARDS)), 0)
    else:
        benchmark = sum(q * d * sum((max(f - leg["strike"], 0)
            if leg["option_type"] == "CALL" else
            max(leg["strike"] - f, 0)) *
            (1 if leg["side"] == "LONG" else -1) for leg in legs)
            for q, d, f in zip(QTY, DISCOUNTS, FORWARDS))
    return {"classification": "SYNTHETIC_TEST_ONLY",
        "company_id": fixture["company_id"],
        "generation_id": fixture["generation_id"],
        "product_code": "VANILLA_OPTION", "structure": structure,
        "base_input_hash": fixture["base_input_hash"],
        "scenario_set_id": fixture["scenario_set_id"],
        "valuation_status": "ZERO_VOL_DEGENERATE_BOUNDARY_ONLY",
        "model_price_benchmark_status": "INDEPENDENT_CASHFLOW_IDENTITY_ONLY",
        "model_price_benchmark_scope": "Zero-volatility deterministic forward path; no nonzero-volatility or production model validation",
        "model_price_benchmark_cny": benchmark,
        "premium_derivation": "40 tonnes times long ASK minus short BID",
        "scenario_cashflows": scenario_cashflows,
        "route_status": "PLANNED", "enterprise_valuation_status": "NOT_ESTABLISHED"}


def main() -> None:
    supplement_dir = HERE / "共享补充数据"
    expected_dir = HERE / "共享预期答案"
    negative_dir = HERE / "共享反例输入"
    supplement_dir.mkdir(exist_ok=True)
    expected_dir.mkdir(exist_ok=True)
    negative_dir.mkdir(exist_ok=True)
    for structure in STRUCTURES:
        fixture, expected = build(structure)
        name = f"VANILLA_OPTION__{structure}.json"
        (supplement_dir / name).write_text(json.dumps(
            fixture, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (expected_dir / name).write_text(json.dumps(
            expected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        negative = {
            "classification": "SYNTHETIC_TEST_ONLY",
            "company_id": fixture["company_id"],
            "generation_id": fixture["generation_id"],
            "product_code": "VANILLA_OPTION", "structure": structure,
            "base_input_hash": fixture["base_input_hash"],
            "scenario_set_id": fixture["scenario_set_id"],
            "base_supplement_ref": "../共享补充数据/" + name,
            "mutation_kind": {
                "CAP": "MISSING_PERIOD_DISCOUNT_REF",
                "FLOOR": "MISSING_PERIOD_VOLATILITY_REF",
                "COLLAR": "SHORT_LEG_BID_ASK_INVERTED",
                "COMMODITY_SWAPTION": "EXERCISE_FORWARD_CURVE_MISSING",
            }[structure],
            "expected_status": "PERIODIC_INPUT_REJECTED",
            "runtime_status": "NOT_CONNECTED",
        }
        if structure == "CAP":
            negative["mutation"] = {"json_path":
                "input_bundle.terms_catalog[0].fields.period_terms.value[1].discount_ref",
                "replacement": None}
        elif structure == "FLOOR":
            negative["mutation"] = {"json_path":
                "input_bundle.terms_catalog[0].fields.period_terms.value[1].volatility_ref",
                "replacement": None}
        elif structure == "COLLAR":
            negative["mutation"] = {"json_path":
                "input_bundle.market_snapshots[0].quotes[SYN_VANILLA_COLLAR_LEG2_BID].fields.price_or_volatility.value",
                "replacement": 2700,
                "reason": "short leg bid 2700 exceeds unchanged ask 2500"}
        else:
            negative["mutation"] = {"json_path":
                "scenario_set.scenarios[DOWN].exercise_forward_curve_at_2030_01_01",
                "replacement": None,
                "reason": "cannot decide whole-swap exercise from future realized fixings"}
        (negative_dir / name).write_text(json.dumps(
            negative, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
