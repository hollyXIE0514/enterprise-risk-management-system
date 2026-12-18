"""Code-owned multi-underlying payoffs and correlated lognormal path estimator."""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from .pricing_analytic import _number, _right
from .pricing_path import PathPrice, _path, _summarize, _time_grid


def _asset_paths(paths: Sequence[Sequence[float]]) -> tuple[tuple[float, ...], ...]:
    if not isinstance(paths, (list, tuple)) or not paths:
        raise ValueError("at least one underlying path is required")
    result = tuple(_path(path) for path in paths)
    if len({len(path) for path in result}) != 1:
        raise ValueError("underlying paths must share a time grid")
    return result


def _fixing(index: int, length: int) -> None:
    if type(index) is not int or not 0 <= index < length:
        raise ValueError("fixing index is outside the common path")


@dataclass(frozen=True)
class BasketPayoff:
    weights: tuple[float, ...]
    strike: float
    right: str
    fixing_index: int

    def __call__(self, paths: Sequence[Sequence[float]]) -> float:
        levels = _asset_paths(paths)
        if (not isinstance(self.weights, (list, tuple)) or
                len(self.weights) != len(levels)):
            raise ValueError("one explicit basket weight per underlying is required")
        weights = tuple(_number("weight", weight, nonnegative=True)
                        for weight in self.weights)
        if not any(weight > 0 for weight in weights):
            raise ValueError("basket needs a positive weight")
        _fixing(self.fixing_index, len(levels[0]))
        basket = math.fsum(weight * path[self.fixing_index]
                           for weight, path in zip(weights, levels))
        return max(_right(self.right) * (basket - _number("strike", self.strike)), 0.0)


@dataclass(frozen=True)
class SpreadPayoff:
    long_underlying_index: int
    short_underlying_index: int
    strike: float
    right: str
    fixing_index: int

    def __call__(self, paths: Sequence[Sequence[float]]) -> float:
        levels = _asset_paths(paths)
        if (type(self.long_underlying_index) is not int or
                type(self.short_underlying_index) is not int or
                not 0 <= self.long_underlying_index < len(levels) or
                not 0 <= self.short_underlying_index < len(levels) or
                self.long_underlying_index == self.short_underlying_index):
            raise ValueError("spread requires two distinct underlying indices")
        _fixing(self.fixing_index, len(levels[0]))
        spread = (levels[self.long_underlying_index][self.fixing_index] -
                  levels[self.short_underlying_index][self.fixing_index])
        return max(_right(self.right) * (spread - _number("strike", self.strike)),
                   0.0)


@dataclass(frozen=True)
class BestWorstPayoff:
    selection: str
    strike: float
    right: str
    fixing_index: int

    def __call__(self, paths: Sequence[Sequence[float]]) -> float:
        levels = _asset_paths(paths)
        if self.selection not in ("BEST", "WORST"):
            raise ValueError("selection must be BEST or WORST")
        _fixing(self.fixing_index, len(levels[0]))
        sign = _right(self.right)
        strike = _number("strike", self.strike)
        payoffs = [max(sign * (path[self.fixing_index] - strike), 0.0)
                   for path in levels]
        return max(payoffs) if self.selection == "BEST" else min(payoffs)


def _correlation_factor(matrix: Sequence[Sequence[float]], count: int) -> list[list[float]]:
    if (not isinstance(matrix, (list, tuple)) or len(matrix) != count or
            any(not isinstance(row, (list, tuple)) or len(row) != count
                for row in matrix)):
        raise ValueError("correlation matrix must match the underlying count")
    values = [[_number("correlation", value) for value in row]
              for row in matrix]
    tolerance = 1e-10
    for i in range(count):
        if abs(values[i][i] - 1) > tolerance:
            raise ValueError("correlation matrix diagonal must be one")
        for j in range(i):
            if (abs(values[i][j]) > 1 + tolerance or
                    abs(values[i][j] - values[j][i]) > tolerance):
                raise ValueError("correlation matrix must be symmetric and bounded")
    factor = [[0.0] * count for _ in range(count)]
    for i in range(count):
        for j in range(i + 1):
            residual = values[i][j] - math.fsum(
                factor[i][k] * factor[j][k] for k in range(j))
            if i == j:
                if residual < -tolerance:
                    raise ValueError("correlation matrix is not positive semidefinite")
                factor[i][j] = math.sqrt(max(residual, 0.0))
            elif factor[j][j] > tolerance:
                factor[i][j] = residual / factor[j][j]
            elif abs(residual) > tolerance:
                raise ValueError("correlation matrix is not positive semidefinite")
    return factor


def price_correlated_lognormal_paths(
        initial_levels: Sequence[float], drift_rates: Sequence[float],
        volatilities: Sequence[float], correlation_matrix: Sequence[Sequence[float]],
        time_grid: Sequence[float], discount_factor: float,
        payoff: Callable[[Sequence[Sequence[float]]], float], *,
        paths: int, seed: int) -> PathPrice:
    """Estimate a European payoff on an explicit common grid and correlation.

    This flat-parameter tool has no curve calibration, cross-commodity unit
    conversion, or early-exercise policy. Those are separate input gates.
    """
    if not isinstance(initial_levels, (list, tuple)) or len(initial_levels) < 2:
        raise ValueError("multi-underlying valuation needs at least two levels")
    count = len(initial_levels)
    if (not isinstance(drift_rates, (list, tuple)) or len(drift_rates) != count or
            not isinstance(volatilities, (list, tuple)) or len(volatilities) != count):
        raise ValueError("one drift and volatility per underlying is required")
    initial = [_number("initial level", value, positive=True)
               for value in initial_levels]
    drifts = [_number("drift rate", value) for value in drift_rates]
    vols = [_number("volatility", value, nonnegative=True) for value in volatilities]
    factor = _correlation_factor(correlation_matrix, count)
    discount_factor = _number("discount_factor", discount_factor, positive=True)
    time_grid = _time_grid(time_grid)
    if type(paths) is not int or paths < 2 or type(seed) is not int or not callable(payoff):
        raise ValueError("path count, integer seed, and code-owned payoff are required")
    rng = random.Random(seed)
    discounted = []
    for _ in range(paths):
        histories = [[level] for level in initial]
        for left, right in zip(time_grid, time_grid[1:]):
            dt = right - left
            normals = [rng.gauss(0, 1) for _ in range(count)] if any(vols) else [0] * count
            for i in range(count):
                correlated = math.fsum(factor[i][j] * normals[j]
                                       for j in range(i + 1))
                try:
                    next_level = histories[i][-1] * math.exp(
                        (drifts[i] - 0.5 * vols[i] ** 2) * dt +
                        vols[i] * math.sqrt(dt) * correlated)
                except OverflowError:
                    raise ValueError("multi-underlying path exceeds finite range") from None
                if not math.isfinite(next_level) or next_level <= 0:
                    raise ValueError("multi-underlying path leaves lognormal domain")
                histories[i].append(next_level)
        cash = _number("path payoff", payoff(tuple(tuple(x) for x in histories)))
        discounted.append(discount_factor * cash)
    return _summarize(discounted, paths, seed)
