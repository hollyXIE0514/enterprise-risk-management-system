"""Continuously monitored single barrier under constant-volatility lognormal paths.

Conditional Brownian-bridge survival handles crossings between simulated
endpoints. This method does not extend to double barriers, jumps, stochastic
volatility, moving barriers, early exercise or immediate rebate payment.
"""

from __future__ import annotations

import math

from .pricing_analytic import _number, _right
from .pricing_path import PathPrice, _time_grid, price_lognormal_paths


def bridge_survival_probability(start: float, end: float, barrier: float,
                                direction: str, volatility: float,
                                interval: float, inclusive: bool) -> float:
    """Conditional probability of no continuous barrier touch on one segment."""
    start = _number("start level", start, positive=True)
    end = _number("end level", end, positive=True)
    barrier = _number("barrier", barrier, positive=True)
    volatility = _number("volatility", volatility, nonnegative=True)
    interval = _number("interval", interval, positive=True)
    if direction not in ("UP", "DOWN") or type(inclusive) is not bool:
        raise ValueError("barrier direction and equality rule must be explicit")
    if volatility == 0:
        if direction == "UP":
            hit = max(start, end) >= barrier if inclusive else max(start, end) > barrier
        else:
            hit = min(start, end) <= barrier if inclusive else min(start, end) < barrier
        return 0.0 if hit else 1.0
    # A diffusion started exactly on a continuous barrier crosses immediately
    # with probability one, including when strict crossing is specified.
    if ((direction == "UP" and max(start, end) >= barrier) or
            (direction == "DOWN" and min(start, end) <= barrier)):
        return 0.0
    if direction == "UP":
        first = math.log(barrier) - math.log(start)
        second = math.log(barrier) - math.log(end)
    else:
        first = math.log(start) - math.log(barrier)
        second = math.log(end) - math.log(barrier)
    variance = volatility * volatility * interval
    if variance == 0:
        return 1.0
    exponent = -2 * first * second / variance
    survival = -math.expm1(exponent)
    if not math.isfinite(survival):
        raise ValueError("bridge survival is not finite")
    return min(1.0, max(0.0, survival))


def price_continuous_single_barrier(
        *, initial_level: float, strike: float, barrier: float,
        direction: str, knock: str, right: str, volatility: float,
        drift_rate: float, time_grid: tuple[float, ...],
        discount_factor: float, rebate_at_expiry: float,
        prior_hit: bool, inclusive: bool, paths: int, seed: int) -> PathPrice:
    """Estimate a European knock-in/out with expiry rebate and fixed barrier.

    The underlying log process has caller-supplied flat risk-neutral drift
    and volatility. The payoff callback integrates out between-grid bridge
    crossing conditional on each sampled pair of endpoint levels.
    """
    _number("initial_level", initial_level, positive=True)
    strike = _number("strike", strike)
    _number("barrier", barrier, positive=True)
    volatility = _number("volatility", volatility, nonnegative=True)
    rebate = _number("rebate_at_expiry", rebate_at_expiry, nonnegative=True)
    sign = _right(right)
    grid = _time_grid(time_grid)
    if knock not in ("IN", "OUT") or direction not in ("UP", "DOWN"):
        raise ValueError("single barrier needs direction and knock kind")
    if type(prior_hit) is not bool or type(inclusive) is not bool:
        raise ValueError("prior hit and boundary equality must be explicit")

    def payoff(levels: tuple[float, ...]) -> float:
        vanilla = max(sign * (levels[-1] - strike), 0.0)
        survival = 0.0 if prior_hit else 1.0
        if not prior_hit:
            for index, (left, right_time) in enumerate(zip(grid, grid[1:])):
                survival *= bridge_survival_probability(
                    levels[index], levels[index + 1], barrier, direction,
                    volatility, right_time - left, inclusive)
                if survival == 0:
                    break
        if knock == "OUT":
            return survival * vanilla + (1 - survival) * rebate
        return (1 - survival) * vanilla + survival * rebate

    return price_lognormal_paths(initial_level, drift_rate, volatility, grid,
                                 discount_factor, payoff, paths=paths, seed=seed)
