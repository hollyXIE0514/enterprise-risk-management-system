"""Continuous two-sided barriers under a flat-volatility lognormal bridge.

Only fixed barriers, European expiry payoff and expiry rebate are covered.
The bridge integrates crossings between sampled endpoints, but does not
model jumps, early exercise, moving barriers or immediate rebate payments.
"""

from __future__ import annotations

import math

from .pricing_analytic import _number, _right
from .pricing_path import PathPrice, _time_grid, price_lognormal_paths


def double_bridge_survival_probability(
        start: float, end: float, lower: float, upper: float,
        volatility: float, interval: float) -> float:
    """Conditional probability of remaining strictly between both barriers."""
    start = _number("start", start, positive=True)
    end = _number("end", end, positive=True)
    lower = _number("lower", lower, positive=True)
    upper = _number("upper", upper, positive=True)
    volatility = _number("volatility", volatility, nonnegative=True)
    interval = _number("interval", interval, positive=True)
    if lower >= upper:
        raise ValueError("lower barrier must be below upper barrier")
    if not (lower < start < upper and lower < end < upper):
        return 0.0
    if volatility == 0:
        return 1.0
    length = math.log(upper / lower)
    x = math.log(start / lower)
    y = math.log(end / lower)
    variance = volatility * volatility * interval
    if not math.isfinite(variance) or variance <= 0:
        raise ValueError("bridge variance is outside finite range")
    if variance / (length * length) <= .25:
        # Method of images, normalized by the unrestricted bridge density.
        count = math.ceil(math.sqrt(2 * variance * 37) / (2 * length)) + 3
        terms = []
        base_squared = (y - x) ** 2
        for k in range(-count, count + 1):
            direct = y - x + 2 * k * length
            reflected = y + x + 2 * k * length
            terms.append(math.exp(-(direct * direct - base_squared) /
                                  (2 * variance)) -
                         math.exp(-(reflected * reflected - base_squared) /
                                  (2 * variance)))
        survival = math.fsum(terms)
    else:
        # Absorbing heat-kernel eigenfunction expansion, better for long spans.
        terms = []
        for n in range(1, 1001):
            exponent = -n * n * math.pi ** 2 * variance / (2 * length ** 2)
            if exponent < -37:
                break
            terms.append(math.exp(exponent) * math.sin(n * math.pi * x / length) *
                         math.sin(n * math.pi * y / length))
        killed = 2 * math.fsum(terms) / length
        free = math.exp(-(y - x) ** 2 / (2 * variance)) / math.sqrt(
            2 * math.pi * variance)
        survival = killed / free
    if not math.isfinite(survival):
        raise ValueError("double-bridge survival is not finite")
    return min(1.0, max(0.0, survival))


def price_continuous_double_barrier(
        *, initial_level: float, strike: float, lower: float, upper: float,
        knock: str, right: str, volatility: float, drift_rate: float,
        time_grid: tuple[float, ...], discount_factor: float,
        rebate_at_expiry: float, prior_hit: bool, paths: int,
        seed: int) -> PathPrice:
    """Price knock-in/out with both fixed barriers and an expiry rebate."""
    initial_level = _number("initial_level", initial_level, positive=True)
    strike = _number("strike", strike)
    lower = _number("lower", lower, positive=True)
    upper = _number("upper", upper, positive=True)
    volatility = _number("volatility", volatility, nonnegative=True)
    rebate = _number("rebate_at_expiry", rebate_at_expiry, nonnegative=True)
    sign = _right(right)
    grid = _time_grid(time_grid)
    if lower >= upper or knock not in ("IN", "OUT") or type(prior_hit) is not bool:
        raise ValueError("double barrier terms must be explicit")

    def payoff(levels: tuple[float, ...]) -> float:
        vanilla = max(sign * (levels[-1] - strike), 0.0)
        survival = 0.0 if prior_hit else 1.0
        if not prior_hit:
            for i, (left, right_time) in enumerate(zip(grid, grid[1:])):
                survival *= double_bridge_survival_probability(
                    levels[i], levels[i + 1], lower, upper, volatility,
                    right_time - left)
                if survival == 0:
                    break
        return (survival * vanilla + (1 - survival) * rebate if knock == "OUT"
                else (1 - survival) * vanilla + survival * rebate)

    return price_lognormal_paths(initial_level, drift_rate, volatility, grid,
                                 discount_factor, payoff, paths=paths, seed=seed)
