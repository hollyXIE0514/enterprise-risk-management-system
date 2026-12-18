"""Held-out least-squares Monte Carlo for Bermudan spot-GBM vanilla options.

The quadratic continuation basis is fitted on one path sample and applied
to an independent sample. This is a limited numerical tool: no market
calibration, path-state exercise, or validated real-contract claim follows.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence

from .pricing_analytic import _number, _right
from .pricing_path import PathPrice, _summarize, _time_grid, price_lognormal_paths


def _paths(spot: float, drift: float, sigma: float, grid: tuple[float, ...],
           count: int, seed: int) -> list[tuple[float, ...]]:
    rng = random.Random(seed)
    result = []
    for _ in range(count):
        levels = [spot]
        for left, right in zip(grid, grid[1:]):
            dt = right - left
            try:
                level = levels[-1] * math.exp(
                    (drift - .5 * sigma * sigma) * dt +
                    sigma * math.sqrt(dt) * rng.gauss(0, 1))
            except OverflowError:
                raise ValueError("LSMC path exceeds finite range") from None
            if not math.isfinite(level) or level <= 0:
                raise ValueError("LSMC path outside positive domain")
            levels.append(level)
        result.append(tuple(levels))
    return result


def _fit_quadratic(points: list[tuple[float, float]]) -> tuple[float, float, float]:
    if len(points) < 3:
        raise ValueError("too few in-the-money paths for continuation regression")
    sums = [math.fsum(x ** power for x, _ in points) for power in range(5)]
    rhs = [math.fsum(x ** power * y for x, y in points)
           for power in range(3)]
    matrix = [[sums[row + col] for col in range(3)] + [rhs[row]]
              for row in range(3)]
    for column in range(3):
        pivot = max(range(column, 3), key=lambda row: abs(matrix[row][column]))
        if abs(matrix[pivot][column]) < 1e-12 * max(1, abs(sums[0])):
            raise ValueError("continuation regression is ill-conditioned")
        matrix[column], matrix[pivot] = matrix[pivot], matrix[column]
        scale = matrix[column][column]
        matrix[column] = [value / scale for value in matrix[column]]
        for row in range(3):
            if row == column:
                continue
            factor = matrix[row][column]
            matrix[row] = [a - factor * b for a, b in
                           zip(matrix[row], matrix[column])]
    coeffs = tuple(matrix[i][3] for i in range(3))
    if not all(math.isfinite(value) for value in coeffs):
        raise ValueError("continuation regression is not finite")
    return coeffs


def price_bermudan_lsmc(
        spot: float, strike: float, rate: float, carry_rate: float,
        volatility: float, time_grid: Sequence[float],
        exercise_indices: Sequence[int], right: str, *, paths: int,
        seed: int) -> PathPrice:
    """Fit quadratic continuation on training paths, value held-out paths."""
    spot = _number("spot", spot, positive=True)
    strike = _number("strike", strike, positive=True)
    rate = _number("rate", rate)
    carry = _number("carry rate", carry_rate)
    sigma = _number("volatility", volatility, nonnegative=True)
    sign = _right(right)
    grid = _time_grid(time_grid)
    if (not isinstance(exercise_indices, (list, tuple)) or
            not exercise_indices or
            any(type(i) is not int or i < 0 or i >= len(grid)
                for i in exercise_indices) or
            tuple(exercise_indices) != tuple(sorted(set(exercise_indices))) or
            exercise_indices[-1] != len(grid) - 1 or
            type(paths) is not int or paths < 10 or type(seed) is not int):
        raise ValueError("ordered exercise grid, paths and integer seed required")
    indices = tuple(exercise_indices)
    intrinsic = lambda level: max(sign * (level - strike), 0.0)
    try:
        expiry_discount = math.exp(-rate * grid[-1])
    except OverflowError:
        raise ValueError("LSMC discount exceeds finite range") from None
    if len(indices) == 1:
        return price_lognormal_paths(spot, rate - carry, sigma, grid,
                                     expiry_discount,
                                     lambda path: intrinsic(path[-1]),
                                     paths=paths, seed=seed)
    if sigma == 0:
        try:
            values = []
            for i in indices:
                level = spot * math.exp((rate - carry) * grid[i])
                if not math.isfinite(level) or level <= 0:
                    raise ValueError("deterministic LSMC level outside positive domain")
                value = math.exp(-rate * grid[i]) * intrinsic(level)
                if not math.isfinite(value):
                    raise ValueError("deterministic LSMC value is not finite")
                values.append(value)
        except OverflowError:
            raise ValueError("deterministic LSMC value exceeds finite range") from None
        return PathPrice(max(values), 0.0, 0, seed)
    training = _paths(spot, rate - carry, sigma, grid, paths, seed)
    evaluation = _paths(spot, rate - carry, sigma, grid, paths, seed + 1)
    cash = [intrinsic(path[-1]) for path in training]
    paid_at = [grid[-1]] * paths
    policies: dict[int, tuple[float, float, float] | None] = {}
    for i in reversed(indices[:-1]):
        if i == 0:
            continue
        points = []
        for path, future_cash, future_time in zip(training, cash, paid_at):
            if intrinsic(path[i]) > 0:
                x = path[i] / strike - 1
                points.append((x, future_cash *
                               math.exp(-rate * (future_time - grid[i]))))
        if not points:
            policies[i] = None
            continue
        coeffs = _fit_quadratic(points)
        policies[i] = coeffs
        for k, path in enumerate(training):
            immediate = intrinsic(path[i])
            if immediate > 0:
                x = path[i] / strike - 1
                continuation = coeffs[0] + coeffs[1] * x + coeffs[2] * x * x
                if immediate >= continuation:
                    cash[k] = immediate
                    paid_at[k] = grid[i]
    exercise_at_zero = False
    if 0 in indices:
        training_continuation = math.fsum(
            amount * math.exp(-rate * paid_time)
            for amount, paid_time in zip(cash, paid_at)) / paths
        if not math.isfinite(training_continuation):
            raise ValueError("time-zero continuation is not finite")
        exercise_at_zero = intrinsic(spot) >= training_continuation
    if exercise_at_zero:
        return PathPrice(intrinsic(spot), 0.0, 0, seed)
    discounted = []
    for path in evaluation:
        chosen = None
        for i in indices[:-1]:
            if i == 0:
                continue
            immediate = intrinsic(path[i])
            if immediate <= 0:
                continue
            coeffs = policies[i]
            if coeffs is None:
                raise ValueError("evaluation exercise has no trained policy")
            x = path[i] / strike - 1
            continuation = coeffs[0] + coeffs[1] * x + coeffs[2] * x * x
            if immediate >= continuation:
                chosen = immediate * math.exp(-rate * grid[i])
                break
        if chosen is None:
            chosen = intrinsic(path[-1]) * expiry_discount
        discounted.append(chosen)
    result = _summarize(discounted, paths, seed)
    return result
