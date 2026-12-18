"""Explicit expiry-settled path rules for selected structured options.

These functions calculate non-discounted payoff per stated terms. They do
not guess term-sheet conventions, model dynamics or interim cash-flow dates.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass

from .pricing_analytic import _number
from .pricing_path import _observations, _path


@dataclass(frozen=True)
class CorridorAccrualPayoff:
    observation_indices: tuple[int, ...]
    lower: float
    upper: float
    cash_per_fixing: float
    inclusive: bool
    prior_in_range_count: int = 0

    def __call__(self, path: Sequence[float]) -> float:
        levels = _path(path)
        indices = _observations(self.observation_indices, len(levels))
        lower = _number("corridor lower", self.lower)
        upper = _number("corridor upper", self.upper)
        cash = _number("cash per fixing", self.cash_per_fixing,
                       nonnegative=True)
        if (lower >= upper or type(self.inclusive) is not bool or
                type(self.prior_in_range_count) is not int or
                self.prior_in_range_count < 0):
            raise ValueError("corridor bounds and fixing state must be explicit")
        count = self.prior_in_range_count
        for i in indices:
            level = levels[i]
            count += (lower <= level <= upper if self.inclusive
                      else lower < level < upper)
        value = cash * count
        if not math.isfinite(value):
            raise ValueError("corridor payoff is not finite")
        return value


@dataclass(frozen=True)
class CliquetPayoff:
    fixing_indices: tuple[int, ...]
    notional: float
    participation: float
    local_floor: float
    local_cap: float
    global_floor: float
    global_cap: float

    def __call__(self, path: Sequence[float]) -> float:
        levels = _path(path)
        indices = _observations(self.fixing_indices, len(levels))
        if len(indices) < 2:
            raise ValueError("cliquet needs at least two fixing levels")
        notional = _number("notional", self.notional, positive=True)
        participation = _number("participation", self.participation,
                                nonnegative=True)
        floor = _number("local floor", self.local_floor)
        cap = _number("local cap", self.local_cap)
        global_floor = _number("global floor", self.global_floor)
        global_cap = _number("global cap", self.global_cap)
        if floor > cap or global_floor > global_cap:
            raise ValueError("cliquet floor exceeds cap")
        returns = []
        for left, right in zip(indices, indices[1:]):
            if levels[left] <= 0 or levels[right] <= 0:
                raise ValueError("relative cliquet requires positive fixings")
            log_ratio = math.log(levels[right]) - math.log(levels[left])
            if participation == 0:
                period_return = 0.0
            elif log_ratio > 50:
                scaled_log = math.log(participation) + log_ratio
                period_return = (cap if scaled_log > math.log(sys.float_info.max)
                                 else math.exp(scaled_log) - participation)
            else:
                period_return = participation * math.expm1(log_ratio)
            if period_return == math.inf:
                period_return = cap
            if not math.isfinite(period_return):
                raise ValueError("cliquet reset return is not finite")
            returns.append(min(cap, max(floor, period_return)))
        aggregate = min(global_cap, max(global_floor, math.fsum(returns)))
        value = notional * aggregate
        if not math.isfinite(value):
            raise ValueError("cliquet payoff is not finite")
        return value


@dataclass(frozen=True)
class AccumulatorPayoff:
    fixing_indices: tuple[int, ...]
    strike: float
    base_quantity: float
    leverage_when_below_strike: float
    knock_out_at_or_above: float | None
    inclusive: bool
    target_gain: float | None = None
    prior_gain: float = 0
    prior_knocked_out: bool = False

    def __call__(self, path: Sequence[float]) -> float:
        """Buyer payoff; each fixing checks knockout, quantity, then target.

        A positive fixing gain is capped to the remaining target. Losses
        retain the stated leveraged quantity and do not reduce target gain.
        All aggregate cash is assumed paid at expiry by this payoff object.
        """
        levels = _path(path)
        indices = _observations(self.fixing_indices, len(levels))
        strike = _number("strike", self.strike)
        quantity = _number("base quantity", self.base_quantity, positive=True)
        leverage = _number("leverage", self.leverage_when_below_strike,
                           positive=True)
        barrier = (None if self.knock_out_at_or_above is None else
                   _number("knockout barrier", self.knock_out_at_or_above))
        target = (None if self.target_gain is None else
                  _number("target gain", self.target_gain, nonnegative=True))
        gain = _number("prior gain", self.prior_gain, nonnegative=True)
        if type(self.inclusive) is not bool or type(self.prior_knocked_out) is not bool:
            raise ValueError("accumulator event conventions must be explicit")
        if self.prior_knocked_out or (target is not None and gain >= target):
            return 0.0
        cashflows = []
        for i in indices:
            level = levels[i]
            if barrier is not None and (level >= barrier if self.inclusive
                                        else level > barrier):
                break
            effective_quantity = quantity * (leverage if level < strike else 1)
            amount = effective_quantity * (level - strike)
            if target is not None and amount > 0:
                amount = min(amount, target - gain)
            if not math.isfinite(amount):
                raise ValueError("accumulator cash flow is not finite")
            cashflows.append(amount)
            gain += max(amount, 0)
            if target is not None and gain >= target:
                break
        value = math.fsum(cashflows)
        if not math.isfinite(value):
            raise ValueError("accumulator payoff is not finite")
        return value


@dataclass(frozen=True)
class DeaccumulatorPayoff:
    fixing_indices: tuple[int, ...]
    strike: float
    base_quantity: float
    leverage_when_above_strike: float
    knock_out_at_or_below: float | None
    inclusive: bool
    target_gain: float | None = None
    prior_gain: float = 0
    prior_knocked_out: bool = False

    def __call__(self, path: Sequence[float]) -> float:
        """Seller payoff; the mirrored accumulator preserves event order."""
        levels = _path(path)
        strike = _number("strike", self.strike)
        barrier = (None if self.knock_out_at_or_below is None else
                   _number("knockout barrier", self.knock_out_at_or_below))
        mirrored = AccumulatorPayoff(
            self.fixing_indices, -strike, self.base_quantity,
            self.leverage_when_above_strike,
            None if barrier is None else -barrier, self.inclusive,
            self.target_gain, self.prior_gain, self.prior_knocked_out)
        return mirrored(tuple(-level for level in levels))
