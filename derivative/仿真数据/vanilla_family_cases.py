"""Batch 3 synthetic model vectors; never an enterprise valuation route.

The values below are invented test assumptions in CNY/tonne and years.  The
per-structure expected answers live separately in vanilla_family_test.py.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.derivative.pricing_analytic import price_black76
from app.derivative.pricing_tree import price_binomial_option


def _case(**terms):
    return {
        "product_code": "VANILLA_OPTION",
        "company_id": "HUNAN_YUNENG_SYNTHETIC_TEST_CASE",
        "base_fixture_ref": "单企业业务基线.json",
        "generation_id": "SYN_COMPLETE_GENERATION_001",
        "source_class": "SYNTHETIC_TEST_ONLY",
        "permission": "TEST_ONLY_NO_ENTERPRISE_INFERENCE",
        "version": "vanilla-family-1",
        "route_status": "PLANNED",
        "pricing_input_status": "MODEL_READY_TEST_ONLY",
        "blockers": ("TERM_TO_MODEL_ADAPTER_NOT_CONNECTED",
                     "INDEPENDENT_MODEL_VALIDATION_NOT_COMPLETE",
                     "ENTERPRISE_CASHFLOW_ROUTE_NOT_CONNECTED"),
        "currency": "CNY", "unit": "CNY/tonne", "quantity_tonnes": 10,
        "underlying_kind": "CASH_SETTLED_COMMODITY_FUTURE",
        **terms,
    }


CASES = {
    "EUROPEAN_CALL": _case(right="CALL", strike=100.0, forward_curve=(100.0,),
        discount_curve=(0.95,), volatility=0.2, expiry_years=1.0,
        exercise_style="EUROPEAN", exercise_steps=(2,)),
    "EUROPEAN_PUT": _case(right="PUT", strike=100.0, forward_curve=(100.0,),
        discount_curve=(0.95,), volatility=0.2, expiry_years=1.0,
        exercise_style="EUROPEAN", exercise_steps=(2,)),
    "AMERICAN_CALL": _case(right="CALL", strike=100.0, forward_curve=(110.0,),
        discount_curve=(math.exp(-0.1),), volatility=0.0, expiry_years=1.0,
        discount_rate=0.1, drift_rate=0.0, exercise_style="AMERICAN",
        exercise_steps=(0, 1, 2)),
    "AMERICAN_PUT": _case(right="PUT", strike=100.0, forward_curve=(90.0,),
        discount_curve=(math.exp(-0.1),), volatility=0.0, expiry_years=1.0,
        discount_rate=0.1, drift_rate=0.0, exercise_style="AMERICAN",
        exercise_steps=(0, 1, 2)),
    "BERMUDAN_CALL": _case(right="CALL", strike=100.0, forward_curve=(110.0,),
        discount_curve=(math.exp(-0.1),), volatility=0.0, expiry_years=1.0,
        discount_rate=0.1, drift_rate=0.0, exercise_style="BERMUDAN",
        exercise_steps=(1, 2)),
    "BERMUDAN_PUT": _case(right="PUT", strike=100.0, forward_curve=(90.0,),
        discount_curve=(math.exp(-0.1),), volatility=0.0, expiry_years=1.0,
        discount_rate=0.1, drift_rate=0.0, exercise_style="BERMUDAN",
        exercise_steps=(1, 2)),
    "CAP": _case(right="CALL", strike=100.0,
        forward_curve=(110.0, 90.0), discount_curve=(0.98, 0.95),
        volatility=0.0, expiry_years=(0.25, 0.5),
        exercise_style="PERIODIC_EUROPEAN", exercise_steps=(1, 2)),
    "FLOOR": _case(right="PUT", strike=100.0,
        forward_curve=(110.0, 90.0), discount_curve=(0.98, 0.95),
        volatility=0.0, expiry_years=(0.25, 0.5),
        exercise_style="PERIODIC_EUROPEAN", exercise_steps=(1, 2)),
    "COLLAR": _case(right="CALL_PUT", strike=(105.0, 95.0),
        forward_curve=(110.0, 90.0), discount_curve=(0.98, 0.95),
        volatility=0.0, expiry_years=(0.25, 0.5),
        exercise_style="PERIODIC_EUROPEAN", exercise_steps=(1, 2),
        legs=(("LONG", "CALL", 105.0), ("SHORT", "PUT", 95.0))),
    "COMMODITY_SWAPTION": _case(right="CALL", strike=100.0,
        forward_curve=(110.0, 100.0), discount_curve=(0.98, 0.95),
        volatility=0.0, expiry_years=0.25,
        exercise_style="EUROPEAN", exercise_steps=(2,),
        underlying_kind="RECEIVE_FLOAT_PAY_FIXED_COMMODITY_SWAP",
        swap_payment_dates=("TEST_T1", "TEST_T2")),
}

# Alternative, nonzero-volatility state specifically exercising the early
# exercise branch of the existing deterministic tree.
VARIANTS = {
    "AMERICAN_PUT_STOCHASTIC": ("AMERICAN_PUT", {
        "forward_curve": (100.0,), "strike": 105.0,
        "volatility": 0.13478894891149457}),
    "BERMUDAN_PUT_STOCHASTIC": ("BERMUDAN_PUT", {
        "forward_curve": (100.0,), "strike": 105.0,
        "volatility": 0.13478894891149457}),
}


def evaluate_variant(name: str) -> dict:
    if name not in VARIANTS:
        raise ValueError("unknown exercise variant")
    structure, changes = VARIANTS[name]
    return evaluate_case(structure, changes)


def _validated(name: str, overrides: dict | None = None) -> dict:
    if name not in CASES:
        raise ValueError("unknown structure")
    case = {**CASES[name], **(overrides or {})}
    if not isinstance(case["volatility"], (int, float)) or not math.isfinite(
            case["volatility"]) or case["volatility"] < 0:
        raise ValueError("volatility is missing or invalid")
    if (not case["discount_curve"] or len(case["discount_curve"]) !=
            len(case["forward_curve"]) or any(
                not isinstance(x, (int, float)) or not 0 < x <= 1
                for x in case["discount_curve"])):
        raise ValueError("discount curve is missing or invalid")
    return case


def payoff_at(name: str, level: float) -> float:
    """One fixing's undiscounted cash payoff, with 10 synthetic tonnes."""
    case = _validated(name)
    if not isinstance(level, (int, float)) or not math.isfinite(level):
        raise ValueError("fixing must be finite")
    quantity = case["quantity_tonnes"]
    if name == "COLLAR":
        return quantity * (max(level - 105.0, 0) - max(95.0 - level, 0))
    if name == "COMMODITY_SWAPTION":
        return quantity * 2 * max(level - case["strike"], 0)
    right = case["right"]
    return quantity * max((level - case["strike"]) if right == "CALL"
                          else (case["strike"] - level), 0)


def exercise_cashflow(name: str, level: float, step: int) -> float:
    """Exercise-state variant: no payment on a date outside the declared grid."""
    case = _validated(name)
    if type(step) is not int or step < 0 or step > 2:
        raise ValueError("exercise step is outside the test grid")
    if step not in case["exercise_steps"]:
        return 0.0
    return payoff_at(name, level)


def evaluate_case(name: str, overrides: dict | None = None) -> dict:
    """Call existing deterministic tools; report test value without route promotion."""
    case = _validated(name, overrides)
    qty = case["quantity_tonnes"]
    if name.startswith(("EUROPEAN_", "AMERICAN_", "BERMUDAN_")):
        if case["exercise_style"] == "EUROPEAN":
            unit = price_black76(case["forward_curve"][0], case["strike"],
                case["volatility"], case["expiry_years"],
                case["discount_curve"][0], case["right"])
        else:
            unit = price_binomial_option(case["forward_curve"][0],
                case["strike"], case["discount_rate"], case["drift_rate"],
                case["volatility"], case["expiry_years"], case["right"],
                case["exercise_style"], steps=2,
                exercise_steps=case["exercise_steps"] if
                    case["exercise_style"] == "BERMUDAN" else ())
        return {"model_value_cny": qty * unit, "cashflows_cny": (),
                "route_status": "PLANNED"}
    if name == "COMMODITY_SWAPTION":
        annuity = sum(case["discount_curve"])
        par_forward = sum(f * d for f, d in zip(case["forward_curve"],
            case["discount_curve"])) / annuity
        unit = price_black76(par_forward, case["strike"],
            case["volatility"], case["expiry_years"], 1.0, "CALL")
        net_swap_pv = sum(d * (f - case["strike"]) for f, d in zip(
            case["forward_curve"], case["discount_curve"]))
        cashflows = (tuple(qty * (f - case["strike"])
                           for f in case["forward_curve"])
                     if net_swap_pv > 0 else
                     tuple(0.0 for _ in case["forward_curve"]))
        return {"model_value_cny": qty * annuity * unit,
                "cashflows_cny": cashflows, "route_status": "PLANNED"}
    if name == "COLLAR":
        cashflows = tuple(qty * (max(f - 105.0, 0) - max(95.0 - f, 0))
                          for f in case["forward_curve"])
        value = qty * sum(d * (price_black76(f, 105.0, 0, t, 1, "CALL") -
            price_black76(f, 95.0, 0, t, 1, "PUT")) for f, d, t in zip(
                case["forward_curve"], case["discount_curve"],
                case["expiry_years"]))
    else:
        cashflows = tuple(qty * max((f - case["strike"]) if name == "CAP"
            else (case["strike"] - f), 0) for f in case["forward_curve"])
        value = qty * sum(d * price_black76(f, case["strike"],
            case["volatility"], t, 1.0, case["right"]) for f, d, t in zip(
                case["forward_curve"], case["discount_curve"],
                case["expiry_years"]))
    return {"model_value_cny": value, "cashflows_cny": cashflows,
            "route_status": "PLANNED"}
