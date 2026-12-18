"""Deterministic check records; they do not enable product/model routes."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from .cashflow_ledger import Cashflow, summarize_cashflows
from .pricing_analytic import _number
from .sensitivities import Sensitivity


@dataclass(frozen=True)
class CheckRecord:
    check_id: str
    passed: bool
    observed: float | None
    limit: float | None
    detail: str


def check_finite_values(values: Mapping[str, float]) -> CheckRecord:
    if not isinstance(values, Mapping) or not values:
        raise ValueError("named numeric outputs are required")
    for name, value in values.items():
        if not isinstance(name, str) or not name:
            raise ValueError("numeric output name is required")
        try:
            _number(name, value)
        except ValueError:
            return CheckRecord("FINITE_VALUES", False, None, None,
                               f"{name} is not a finite number")
    return CheckRecord("FINITE_VALUES", True, None, None,
                       "all named outputs are finite")


def check_independent_value(primary: float, independent: float, *,
                            absolute_tolerance: float,
                            relative_tolerance: float) -> CheckRecord:
    absolute = _number("absolute tolerance", absolute_tolerance,
                       nonnegative=True)
    relative = _number("relative tolerance", relative_tolerance,
                       nonnegative=True)
    try:
        first = _number("primary value", primary)
        second = _number("independent value", independent)
    except ValueError:
        return CheckRecord("INDEPENDENT_VALUE", False, None, None,
                           "one value is not finite")
    difference = abs(first - second)
    limit = absolute + relative * max(abs(first), abs(second))
    if not math.isfinite(difference) or not math.isfinite(limit):
        return CheckRecord("INDEPENDENT_VALUE", False, None, None,
                           "difference or tolerance is not finite")
    return CheckRecord("INDEPENDENT_VALUE", difference <= limit,
                       difference, limit, "absolute difference between methods")


def check_ledger_reconciliation(
    flows: Sequence[Cashflow], discount_factors: Mapping[date, float], *,
    reported_nominal: float, reported_pv: float, tolerance: float,
) -> CheckRecord:
    limit = _number("ledger tolerance", tolerance, nonnegative=True)
    summary = summarize_cashflows(flows, discount_factors)
    try:
        nominal = _number("reported nominal", reported_nominal)
        pv = _number("reported PV", reported_pv)
    except ValueError:
        return CheckRecord("LEDGER_RECONCILIATION", False, None, limit,
                           "reported totals are not finite")
    nominal_gap = abs(summary.nominal_total - nominal)
    pv_gap = abs(summary.present_value - pv)
    gap = max(nominal_gap, pv_gap)
    return CheckRecord("LEDGER_RECONCILIATION",
                       math.isfinite(gap) and gap <= limit,
                       gap if math.isfinite(gap) else None, limit,
                       "maximum nominal or present-value difference")


def check_sensitivity_convergence(
    sensitivity: Sensitivity, *, absolute_tolerance: float,
    relative_tolerance: float,
) -> CheckRecord:
    """Check both first and second derivative step refinement."""
    if not isinstance(sensitivity, Sensitivity):
        raise ValueError("Sensitivity result is required")
    absolute = _number("absolute tolerance", absolute_tolerance,
                       nonnegative=True)
    relative = _number("relative tolerance", relative_tolerance,
                       nonnegative=True)
    first_limit = absolute + relative * abs(sensitivity.first)
    first_ok = sensitivity.refinement_error <= first_limit
    second_ok = True
    second_limit = 0.0
    second_error = 0.0
    if sensitivity.second is not None:
        if sensitivity.second_refinement_error is None:
            return CheckRecord("SENSITIVITY_CONVERGENCE", False, None, None,
                               "second derivative refinement is missing")
        second_error = sensitivity.second_refinement_error
        second_limit = absolute + relative * abs(sensitivity.second)
        second_ok = second_error <= second_limit
    observed = max(sensitivity.refinement_error, second_error)
    limit = max(first_limit, second_limit)
    passed = (all(math.isfinite(x) for x in
                  (observed, limit, sensitivity.first)) and
              (sensitivity.second is None or math.isfinite(sensitivity.second)) and
              first_ok and second_ok)
    return CheckRecord("SENSITIVITY_CONVERGENCE", passed,
                       observed if math.isfinite(observed) else None,
                       limit if math.isfinite(limit) else None,
                       "first and second derivative bump refinement")
