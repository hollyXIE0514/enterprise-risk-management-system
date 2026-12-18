"""Code-owned discrete path payoffs and a flat-parameter lognormal estimator.

This module does not infer contract terms or generate market observations.
Continuous barriers, early exercise and product-specific shark-fin or ladder
payoffs need separate validated rules; they are not approximated here.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from .pricing_analytic import _number, _right


def _path(path: Sequence[float]) -> tuple[float, ...]:
    if not isinstance(path, (list, tuple)) or not path:
        raise ValueError("path must contain observed levels")
    return tuple(_number("path level", value) for value in path)


def _observations(indices: Sequence[int], length: int) -> tuple[int, ...]:
    if (not isinstance(indices, (list, tuple)) or not indices or
            any(type(index) is not int or index < 0 or index >= length
                for index in indices) or
            tuple(indices) != tuple(sorted(set(indices)))):
        raise ValueError("observation indices must be unique, ordered, and in the path")
    return tuple(indices)


def _time_grid(values: Sequence[float]) -> tuple[float, ...]:
    if not isinstance(values, (list, tuple)) or len(values) < 2:
        raise ValueError("time_grid must increase from zero")
    grid = tuple(_number("time_grid value", value) for value in values)
    if grid[0] != 0 or any(left >= right for left, right in zip(grid, grid[1:])):
        raise ValueError("time_grid must increase from zero")
    return grid


@dataclass(frozen=True)
class FixedAsianPayoff:
    right: str
    strike: float
    fixing_indices: tuple[int, ...]

    def __call__(self, path: Sequence[float]) -> float:
        levels = _path(path)
        sign = _right(self.right)
        strike = _number("strike", self.strike)
        indices = _observations(self.fixing_indices, len(levels))
        average = math.fsum(levels[i] for i in indices) / len(indices)
        return max(sign * (average - strike), 0.0)


@dataclass(frozen=True)
class FloatingAsianPayoff:
    right: str
    fixing_indices: tuple[int, ...]

    def __call__(self, path: Sequence[float]) -> float:
        levels = _path(path)
        sign = _right(self.right)
        indices = _observations(self.fixing_indices, len(levels))
        average = math.fsum(levels[i] for i in indices) / len(indices)
        return max(sign * (levels[-1] - average), 0.0)


@dataclass(frozen=True)
class BarrierPayoff:
    right: str
    strike: float
    barrier_type: str
    barrier: float
    observation_indices: tuple[int, ...]
    inclusive: bool
    rebate_at_expiry: float
    monitoring: str = "DISCRETE"

    def __call__(self, path: Sequence[float]) -> float:
        levels = _path(path)
        sign = _right(self.right)
        strike = _number("strike", self.strike)
        barrier = _number("barrier", self.barrier)
        rebate = _number("rebate_at_expiry", self.rebate_at_expiry,
                         nonnegative=True)
        if self.monitoring != "DISCRETE":
            raise ValueError("continuous barrier monitoring needs a separate method")
        if type(self.inclusive) is not bool:
            raise ValueError("barrier equality convention must be explicit")
        if self.barrier_type not in ("UP_IN", "UP_OUT", "DOWN_IN", "DOWN_OUT"):
            raise ValueError("unknown barrier type")
        indices = _observations(self.observation_indices, len(levels))
        upwards = self.barrier_type.startswith("UP")
        def crossed(value: float) -> bool:
            if upwards:
                return value >= barrier if self.inclusive else value > barrier
            return value <= barrier if self.inclusive else value < barrier
        hit = any(crossed(levels[i]) for i in indices)
        active = hit if self.barrier_type.endswith("IN") else not hit
        return max(sign * (levels[-1] - strike), 0.0) if active else rebate


@dataclass(frozen=True)
class FixedLookbackPayoff:
    right: str
    strike: float
    observation_indices: tuple[int, ...]

    def __call__(self, path: Sequence[float]) -> float:
        levels = _path(path)
        sign = _right(self.right)
        strike = _number("strike", self.strike)
        indices = _observations(self.observation_indices, len(levels))
        extremum = max(levels[i] for i in indices) if sign == 1 else min(
            levels[i] for i in indices)
        return max(sign * (extremum - strike), 0.0)


@dataclass(frozen=True)
class FloatingLookbackPayoff:
    right: str
    observation_indices: tuple[int, ...]

    def __call__(self, path: Sequence[float]) -> float:
        levels = _path(path)
        sign = _right(self.right)
        indices = _observations(self.observation_indices, len(levels))
        extremum = min(levels[i] for i in indices) if sign == 1 else max(
            levels[i] for i in indices)
        return max(sign * (levels[-1] - extremum), 0.0)


@dataclass(frozen=True)
class ForwardStartPayoff:
    right: str
    strike_ratio: float
    strike_fixing_index: int

    def __call__(self, path: Sequence[float]) -> float:
        levels = _path(path)
        sign = _right(self.right)
        ratio = _number("strike_ratio", self.strike_ratio, positive=True)
        if (type(self.strike_fixing_index) is not int or
                not 0 <= self.strike_fixing_index < len(levels) - 1):
            raise ValueError("forward-start strike must fix before expiry")
        return max(sign * (levels[-1] - ratio * levels[self.strike_fixing_index]),
                   0.0)


@dataclass(frozen=True)
class DigitalPayoff:
    right: str
    strike: float
    cash_payout: float
    inclusive: bool

    def __call__(self, path: Sequence[float]) -> float:
        levels = _path(path)
        sign = _right(self.right)
        strike = _number("strike", self.strike)
        cash = _number("cash_payout", self.cash_payout, nonnegative=True)
        if type(self.inclusive) is not bool:
            raise ValueError("digital equality convention must be explicit")
        crossed = sign * (levels[-1] - strike)
        return cash if (crossed >= 0 if self.inclusive else crossed > 0) else 0.0


@dataclass(frozen=True)
class PathPrice:
    value: float
    standard_error: float
    paths: int
    seed: int


def _summarize(discounted: list[float], paths: int, seed: int) -> PathPrice:
    if any(not math.isfinite(value) for value in discounted):
        raise ValueError("discounted path payoff is not finite")
    try:
        mean = math.fsum(value / paths for value in discounted)
        deviations = [value - mean for value in discounted]
        scale = max(abs(value) for value in deviations)
        standard_error = (0.0 if scale == 0 else scale * math.sqrt(
            math.fsum((value / scale) ** 2 for value in deviations) /
            (paths * (paths - 1))))
    except (OverflowError, ValueError):
        raise ValueError("path estimate is outside finite range") from None
    if not math.isfinite(mean) or not math.isfinite(standard_error):
        raise ValueError("path estimate is not finite")
    return PathPrice(mean, standard_error, paths, seed)


def price_lognormal_paths(initial_level: float, drift_rate: float,
                          volatility: float, time_grid: Sequence[float],
                          discount_factor: float,
                          payoff: Callable[[Sequence[float]], float], *,
                          paths: int, seed: int) -> PathPrice:
    """Estimate a European, discrete-monitoring payoff on explicit dates.

    Flat risk-neutral drift and lognormal volatility are caller-supplied;
    this is not a volatility calibration or a continuous-barrier method.
    Standard error is sampling error only, not model or calibration error.
    """
    initial_level = _number("initial_level", initial_level, positive=True)
    drift_rate = _number("drift_rate", drift_rate)
    volatility = _number("volatility", volatility, nonnegative=True)
    discount_factor = _number("discount_factor", discount_factor, positive=True)
    time_grid = _time_grid(time_grid)
    if type(paths) is not int or paths < 2:
        raise ValueError("at least two paths are required for a standard error")
    if type(seed) is not int or not callable(payoff):
        raise ValueError("an integer seed and code-owned payoff are required")
    rng = random.Random(seed)
    discounted = []
    for _ in range(paths):
        levels = [initial_level]
        for left, right in zip(time_grid, time_grid[1:]):
            dt = right - left
            shock = 0 if volatility == 0 else rng.gauss(0, 1)
            try:
                next_level = levels[-1] * math.exp(
                    (drift_rate - 0.5 * volatility ** 2) * dt +
                    volatility * math.sqrt(dt) * shock)
            except OverflowError:
                raise ValueError("simulated level exceeds finite range") from None
            if not math.isfinite(next_level) or next_level <= 0:
                raise ValueError("simulated level is outside lognormal domain")
            levels.append(next_level)
        cash = _number("path payoff", payoff(tuple(levels)))
        discounted.append(discount_factor * cash)
    return _summarize(discounted, paths, seed)


def price_normal_paths(initial_level: float, drift_rate: float,
                       normal_volatility: float, time_grid: Sequence[float],
                       discount_factor: float,
                       payoff: Callable[[Sequence[float]], float], *,
                       paths: int, seed: int) -> PathPrice:
    """Estimate a European discrete payoff under arithmetic Brownian motion.

    ``normal_volatility`` has price units per square-root year. Negative
    levels are permitted. This is a separate model choice, never an automatic
    fallback from a lognormal valuation.
    """
    initial_level = _number("initial_level", initial_level)
    drift_rate = _number("drift_rate", drift_rate)
    normal_volatility = _number("normal_volatility", normal_volatility,
                                nonnegative=True)
    discount_factor = _number("discount_factor", discount_factor, positive=True)
    time_grid = _time_grid(time_grid)
    if type(paths) is not int or paths < 2:
        raise ValueError("at least two paths are required for a standard error")
    if type(seed) is not int or not callable(payoff):
        raise ValueError("an integer seed and code-owned payoff are required")
    rng = random.Random(seed)
    discounted = []
    for _ in range(paths):
        levels = [initial_level]
        for left, right in zip(time_grid, time_grid[1:]):
            dt = right - left
            shock = 0 if normal_volatility == 0 else rng.gauss(0, 1)
            next_level = (levels[-1] + drift_rate * dt +
                          normal_volatility * math.sqrt(dt) * shock)
            if not math.isfinite(next_level):
                raise ValueError("normal path level is not finite")
            levels.append(next_level)
        cash = _number("path payoff", payoff(tuple(levels)))
        discounted.append(discount_factor * cash)
    return _summarize(discounted, paths, seed)
