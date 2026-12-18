"""Additional contract-explicit payoffs for prioritized commodity options.

The caller must map actual fixing dates and seasoned state from RiskCase.
Every observation here is discrete; these payoffs do not imply continuous
monitoring, immediate rebates, early exercise or a specific pricing model.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .pricing_analytic import _number, _right
from .pricing_path import _observations, _path


@dataclass(frozen=True)
class WeightedAsianPayoff:
    right: str
    strike_kind: str
    fixed_strike: float | None
    fixing_indices: tuple[int, ...]
    fixing_weights: tuple[float, ...]
    prior_weighted_sum: float
    prior_weight: float

    def __call__(self, path: Sequence[float]) -> float:
        levels = _path(path)
        sign = _right(self.right)
        indices = (() if isinstance(self.fixing_indices, (list, tuple)) and
                   not self.fixing_indices else
                   _observations(self.fixing_indices, len(levels)))
        if (not isinstance(self.fixing_weights, (list, tuple)) or
                len(self.fixing_weights) != len(indices)):
            raise ValueError("each Asian fixing needs an explicit weight")
        weights = tuple(_number("fixing weight", w, positive=True)
                        for w in self.fixing_weights)
        prior_sum = _number("prior weighted sum", self.prior_weighted_sum)
        prior_weight = _number("prior weight", self.prior_weight,
                               nonnegative=True)
        if prior_weight == 0 and prior_sum != 0:
            raise ValueError("prior fixings cannot have value without weight")
        total_weight = prior_weight + math.fsum(weights)
        if total_weight <= 0:
            raise ValueError("Asian average needs a historical or future fixing")
        average = (prior_sum + math.fsum(w * levels[i]
                                         for i, w in zip(indices, weights))) / total_weight
        if not math.isfinite(average):
            raise ValueError("weighted Asian average is not finite")
        if self.strike_kind == "FIXED":
            strike = _number("fixed strike", self.fixed_strike)
            return max(sign * (average - strike), 0.0)
        if self.strike_kind == "FLOATING" and self.fixed_strike is None:
            return max(sign * (levels[-1] - average), 0.0)
        raise ValueError("Asian strike kind and fixed-strike field conflict")


@dataclass(frozen=True)
class DoubleBarrierPayoff:
    right: str
    strike: float
    knock: str
    lower_barrier: float
    upper_barrier: float
    observation_indices: tuple[int, ...]
    lower_inclusive: bool
    upper_inclusive: bool
    rebate_at_expiry: float
    prior_hit: bool

    def __call__(self, path: Sequence[float]) -> float:
        levels = _path(path)
        sign = _right(self.right)
        strike = _number("strike", self.strike)
        low = _number("lower barrier", self.lower_barrier)
        high = _number("upper barrier", self.upper_barrier)
        rebate = _number("rebate_at_expiry", self.rebate_at_expiry,
                         nonnegative=True)
        if not low < high or self.knock not in ("IN", "OUT"):
            raise ValueError("double-barrier levels or knock kind are invalid")
        if any(type(flag) is not bool for flag in
               (self.lower_inclusive, self.upper_inclusive, self.prior_hit)):
            raise ValueError("double-barrier boundary and prior state must be explicit")
        indices = (() if isinstance(self.observation_indices, (list, tuple)) and
                   not self.observation_indices else
                   _observations(self.observation_indices, len(levels)))
        hit = self.prior_hit or any(
            (levels[i] <= low if self.lower_inclusive else levels[i] < low) or
            (levels[i] >= high if self.upper_inclusive else levels[i] > high)
            for i in indices)
        active = hit if self.knock == "IN" else not hit
        return max(sign * (levels[-1] - strike), 0.0) if active else rebate


@dataclass(frozen=True)
class SeasonedLookbackPayoff:
    right: str
    strike_kind: str
    fixed_strike: float | None
    observation_indices: tuple[int, ...]
    prior_extremum: float | None

    def __call__(self, path: Sequence[float]) -> float:
        levels = _path(path)
        sign = _right(self.right)
        indices = (() if isinstance(self.observation_indices, (list, tuple)) and
                   not self.observation_indices else
                   _observations(self.observation_indices, len(levels)))
        use_max = (sign == 1) if self.strike_kind == "FIXED" else (sign == -1)
        if self.strike_kind not in ("FIXED", "FLOATING"):
            raise ValueError("lookback strike kind is unknown")
        observed = [levels[i] for i in indices]
        if self.prior_extremum is not None:
            observed.append(_number("prior extremum", self.prior_extremum))
        if not observed:
            raise ValueError("lookback needs a prior or future observation")
        extremum = max(observed) if use_max else min(observed)
        if self.strike_kind == "FIXED":
            strike = _number("fixed strike", self.fixed_strike)
            return max(sign * (extremum - strike), 0.0)
        if self.fixed_strike is not None:
            raise ValueError("floating lookback must not have a fixed strike")
        return max(sign * (levels[-1] - extremum), 0.0)


@dataclass(frozen=True)
class FixedAfterStartPayoff:
    right: str
    fixed_strike: float

    def __call__(self, path: Sequence[float]) -> float:
        levels = _path(path)
        return max(_right(self.right) *
                   (levels[-1] - _number("fixed strike", self.fixed_strike)), 0.0)
