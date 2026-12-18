"""Isolated scenario adapter for the existing deterministic linear tools.

This is test-only term mapping. It is neither a production ModelRun nor a
claim that the PLANNED product/model has passed enterprise acceptance.
"""

from __future__ import annotations

import math

from app.derivative.pricing_futures import (
    FundingPeriod, FuturesMark, price_futures_marks,
)
from app.derivative.pricing_linear import (
    LinearPeriod, price_forward_settlement, price_linear_periods,
)

STRUCTURES = frozenset({
    "FUTURE", "FORWARD", "FIXED_FLOATING_SWAP", "BASIS_SWAP", "INDEX_SWAP",
})


def _number(value, *, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("numeric synthetic term required")
    if not math.isfinite(value) or (positive and value <= 0):
        raise ValueError("invalid synthetic numeric term")
    return value


def _row(time, amount, present_value):
    return [time, round(amount, 6), round(present_value, 6)]


def _reject(reason):
    return {"status": "INPUT_REJECTED", "classification": "SYNTHETIC_TEST_ONLY",
            "reason": reason}


def _validate(cases):
    manifest = cases["manifest"]
    provenance = cases["provenance"]
    convention = cases["market_conventions"]
    if (manifest["classification"] != "SYNTHETIC_TEST_ONLY" or
            manifest["product_code"] != "COMMODITY_LINEAR" or
            manifest["company_id"] != "HUNAN_YUNENG_SYNTHETIC_TEST_CASE" or
            manifest["base_fixture_ref"] != "单企业业务基线.json" or
            manifest["generation_id"] != "SYN_COMPLETE_GENERATION_001" or
            manifest["model_catalog_status"] != "PLANNED" or
            not provenance["source_id"] or
            not provenance["source_version"] or
            provenance["source_classification"] != "SYNTHETIC_MARKET_AND_CONTRACT" or
            provenance["permission"]["internal_calculation"] != "ALLOWED" or
            provenance["observed_at"] > manifest["as_of"] or
            convention["scenario_status"] != "FROZEN_SYNTHETIC_PATHS_NOT_OBSERVED_MARKET"):
        raise ValueError("provenance, permission, or scope gate")
    if set(cases["terms"]) != STRUCTURES or set(cases["market_scenarios"]) != {"BASE", "UP", "DOWN"}:
        raise ValueError("five structures and three frozen paths required")
    times = convention["valuation_times_years"]
    discounts = convention["discount_curve"]
    if (len(times) != 2 or len(discounts) != 2 or
            len(convention["fixing_dates"]) != 2 or
            len(convention["payment_dates"]) != 2 or
            not 0 < _number(times[0]) < _number(times[1]) or
            any(_number(df, positive=True) > 1 for df in discounts)):
        raise ValueError("invalid two-period time or discount curve")
    if not (convention["fixing_dates"] == sorted(convention["fixing_dates"]) and
            convention["payment_dates"] == sorted(convention["payment_dates"])):
        raise ValueError("fixing or payment dates out of order")
    for name, term in cases["terms"].items():
        if (term["generation_id"] != manifest["generation_id"] or
                term["classification"] != "SYNTHETIC_CONTRACT" or
                term["commodity_id"] != convention["commodity_id"] or
                term["unit"] != convention["price_unit"] or
                term["currency"] != convention["currency"] or
                term["settlement_rule"] == "" or
                term["margin_or_collateral_rule"] == ""):
            raise ValueError(f"{name}: term identity or unit mismatch")
        _number(term["quantity"], positive=True)
        _number(term["contract_multiplier"], positive=True)
        n = 1 if name == "FORWARD" else 2
        if (len(term["fixing_dates"]) != n or len(term["payment_dates"]) != n or
                len(term["delivery_schedule"]) != n or
                term["fixing_dates"] != convention["fixing_dates"][-n:] or
                term["payment_dates"] != convention["payment_dates"][-n:]):
            raise ValueError(f"{name}: event schedule mismatch")
        if name == "FUTURE":
            if len(term["funding_balances"]) != 2:
                raise ValueError("futures funding path incomplete")
            for balance in term["funding_balances"]:
                _number(balance)
            _number(term["funding_spread"])
            _number(term["fee_upfront"])
            _number(term["entry_price"])
        else:
            if _number(term["credit_charge_per_tonne"]) < 0:
                raise ValueError(f"{name}: negative credit charge")
    for scenario, path in cases["market_scenarios"].items():
        for key in ("forward_curve", "local_index", "basket_component_a", "basket_component_b"):
            if len(path[key]) != 2:
                raise ValueError(f"{scenario}: incomplete {key} fixing")
            for value in path[key]:
                _number(value)
    definition = cases["terms"]["INDEX_SWAP"]["index_definition"]
    if (definition["components"] != ["basket_component_a", "basket_component_b"] or
            definition["fixing_rule"] != "SAME_DATE_WEIGHTED_SUM" or
            len(definition["weights"]) != 2 or
            not math.isclose(sum(definition["weights"]), 1, abs_tol=1e-12)):
        raise ValueError("index fixing definition mismatch")
    for weight in definition["weights"]:
        _number(weight, positive=True)


def _calculate(name, term, path, convention):
    times = convention["valuation_times_years"]
    discounts = convention["discount_curve"]
    q = term["quantity"]
    m = term["contract_multiplier"]
    if name == "FUTURE":
        marks = [FuturesMark(0, term["entry_price"], 1)] + [
            FuturesMark(t, price, df)
            for t, price, df in zip(times, path["forward_curve"], discounts)
        ]
        starts = [0] + times[:-1]
        funding = [FundingPeriod(start, end, balance, term["funding_spread"], df)
                   for start, end, balance, df in zip(
                       starts, times, term["funding_balances"], discounts)]
        priced = price_futures_marks(marks, term["position_side"], q, m, funding)
        fee = term["fee_upfront"]
        cashflows = {
            "settlement": [_row(x.payment_time, x.amount, x.present_value)
                           for x in priced.variation_cashflows],
            "funding": [_row(x.payment_time, -x.amount, -x.present_value)
                        for x in priced.funding_cashflows],
            "fee": [_row(0, -fee, -fee)],
        }
        gross = priced.variation_present_value
        cost = priced.funding_cost_present_value + fee
    else:
        if name == "FORWARD":
            priced = price_forward_settlement(
                path[term["price_index"]][-1], term["delivery_price"], q, m,
                discounts[-1], times[-1], term["position_side"])
        else:
            if name == "BASIS_SWAP":
                receive = path[term["price_index"]]
                pay = [x + term["fixed_basis"] for x in path[term["benchmark_index"]]]
            elif name == "INDEX_SWAP":
                definition = term["index_definition"]
                receive = [sum(path[key][i] * weight for key, weight in zip(
                    definition["components"], definition["weights"])) for i in range(2)]
                pay = [term["fixed_price"]] * 2
            else:
                receive = path[term["price_index"]]
                pay = [term["fixed_price"]] * 2
            periods = [LinearPeriod(t, r, p, q, m, df) for t, r, p, df in zip(
                times, receive, pay, discounts)]
            priced = price_linear_periods(periods, term["position_side"])
        credit = q * m * term["credit_charge_per_tonne"]
        cost_times = times[-1:] if name == "FORWARD" else times
        cost_dfs = discounts[-1:] if name == "FORWARD" else discounts
        cashflows = {
            "settlement": [_row(x.payment_time, x.amount, x.present_value)
                           for x in priced.cashflows],
            "credit": [_row(t, -credit, -credit * df)
                       for t, df in zip(cost_times, cost_dfs)],
        }
        gross = priced.present_value
        cost = sum(credit * df for df in cost_dfs)
    return {"cashflows": cashflows, "gross_pv": round(gross, 6),
            "cost_pv": round(cost, 6), "net_pv": round(gross - cost, 6)}


def run_linear_family(cases):
    """Compute three synthetic paths for five structures, or fail closed."""
    try:
        _validate(cases)
        output = {name: {scenario: _calculate(name, term, path,
                  cases["market_conventions"])
                  for scenario, path in cases["market_scenarios"].items()}
                  for name, term in cases["terms"].items()}
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        return _reject(str(exc))
    return {"status": "TEST_ONLY_CALCULATED",
            "classification": "SYNTHETIC_TEST_ONLY",
            "generation_id": cases["manifest"]["generation_id"],
            "model_catalog_status": "PLANNED", "structures": output}
