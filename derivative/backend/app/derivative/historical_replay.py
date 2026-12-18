"""Date-ordered replay of supplied observations and code-owned state rules.

This core does not fetch history, build signals, infer rebalancing rules, or
declare observed enterprise profit. Each emitted cash flow is dated at the
current replay date; future settlements need a separate pending-flow layer.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType

from .cashflow_ledger import Cashflow, validate_cashflows
from .enterprise_pnl import EnterprisePnl, calculate_enterprise_pnl
from .pricing_analytic import _number


@dataclass(frozen=True)
class HistoricalObservation:
    as_of: date
    observed_at: date
    available_at: date
    factors: Mapping[str, float]


@dataclass(frozen=True)
class ReplayTransition:
    next_state: Mapping[str, float]
    cashflows: tuple[Cashflow, ...]


@dataclass(frozen=True)
class ReplayDay:
    as_of: date
    net_cashflow: float
    cumulative_cashflow: float


@dataclass(frozen=True)
class ReplayResult:
    currency: str
    days: tuple[ReplayDay, ...]
    final_state: Mapping[str, float]
    cashflows: tuple[Cashflow, ...]
    enterprise_pnl: EnterprisePnl


def _state(values: Mapping[str, float], name: str) -> Mapping[str, float]:
    if not isinstance(values, Mapping):
        raise ValueError(f"{name} must be an explicit factor mapping")
    checked = {}
    for key, value in values.items():
        if not isinstance(key, str) or not key:
            raise ValueError(f"{name} keys must be nonempty strings")
        checked[key] = _number(key, value)
    return MappingProxyType(checked)


def replay_history(
    observations: Sequence[HistoricalObservation],
    initial_state: Mapping[str, float],
    code_owned_step: Callable[[Mapping[str, float], Mapping[str, float], date],
                              ReplayTransition],
) -> ReplayResult:
    """Replay supplied vintages with a fixed, code-owned transition rule."""
    if (not isinstance(observations, (list, tuple)) or not observations or
            not callable(code_owned_step)):
        raise ValueError("supplied history and code-owned step rule required")
    state = _state(initial_state, "initial state")
    checked = []
    previous = None
    for point in observations:
        if not isinstance(point, HistoricalObservation) or any(
                type(day) is not date for day in
                (point.as_of, point.observed_at, point.available_at)):
            raise ValueError("each historical point needs actual dates")
        if (point.observed_at > point.available_at or
                point.available_at > point.as_of or
                previous is not None and point.as_of <= previous):
            raise ValueError("history must be ordered and available by decision date")
        checked.append((point.as_of, _state(point.factors, "observed factors")))
        previous = point.as_of
    flows: list[Cashflow] = []
    days = []
    cumulative = 0.0
    for as_of, factors in checked:
        transition = code_owned_step(state, factors, as_of)
        if not isinstance(transition, ReplayTransition):
            raise ValueError("step must return a ReplayTransition")
        next_state = _state(transition.next_state, "next state")
        if not isinstance(transition.cashflows, (tuple, list)):
            raise ValueError("step cash flows must be a sequence")
        for flow in transition.cashflows:
            if not isinstance(flow, Cashflow) or flow.payment_date != as_of:
                raise ValueError("replay cash flow must settle on current date")
        flows.extend(transition.cashflows)
        day_net = _number("day net", math.fsum(
            flow.amount for flow in transition.cashflows))
        cumulative = _number("cumulative net", math.fsum((cumulative, day_net)))
        days.append(ReplayDay(as_of, day_net, cumulative))
        state = next_state
    validated, currency = validate_cashflows(tuple(flows))
    pnl = calculate_enterprise_pnl(validated)
    return ReplayResult(currency, tuple(days), state, validated, pnl)
