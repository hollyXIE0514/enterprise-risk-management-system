"""Explicit truncated Gaussian quadrature for European terminal payoffs.

The caller selects standard-normal truncation and an even Simpson grid.
Results carry integration truncation/grid error; no market calibration,
early exercise, or numerical error estimate is inferred here.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from .pricing_analytic import _number


def _integrate(forward: float, scale: float, discount: float,
               payoff: Callable[[float], float], grid_intervals: int,
               z_limit: float, *, lognormal: bool) -> float:
    if (type(grid_intervals) is not int or grid_intervals < 2 or
            grid_intervals % 2 or not callable(payoff)):
        raise ValueError("even Simpson grid and code-owned payoff required")
    limit = _number("normal truncation", z_limit, positive=True)
    if scale == 0:
        result = discount * _number("terminal payoff", payoff(forward))
        if not math.isfinite(result):
            raise ValueError("quadrature total is not finite")
        return result
    width = 2 * limit / grid_intervals
    terms = []
    for i in range(grid_intervals + 1):
        z = -limit + i * width
        if lognormal:
            try:
                level = forward * math.exp(-.5 * scale * scale + scale * z)
            except OverflowError:
                raise ValueError("quadrature level exceeds finite range") from None
        else:
            level = forward + scale * z
        if not math.isfinite(level) or (lognormal and level <= 0):
            raise ValueError("quadrature level outside model domain")
        cash = _number("terminal payoff", payoff(level))
        density = math.exp(-.5 * z * z) / math.sqrt(2 * math.pi)
        weight = 1 if i in (0, grid_intervals) else 4 if i % 2 else 2
        terms.append(weight * density * cash)
    try:
        result = discount * width / 3 * math.fsum(terms)
    except OverflowError:
        raise ValueError("quadrature total exceeds finite range") from None
    if not math.isfinite(result):
        raise ValueError("quadrature total is not finite")
    return result


def price_lognormal_quadrature(
        forward: float, volatility: float, expiry: float,
        discount_factor: float, payoff: Callable[[float], float], *,
        grid_intervals: int, z_limit: float) -> float:
    """Integrate a terminal payoff under a lognormal forward distribution."""
    forward = _number("forward", forward, positive=True)
    volatility = _number("volatility", volatility, nonnegative=True)
    expiry = _number("expiry", expiry, nonnegative=True)
    discount = _number("discount factor", discount_factor, positive=True)
    return _integrate(forward, volatility * math.sqrt(expiry), discount,
                      payoff, grid_intervals, z_limit, lognormal=True)


def price_normal_quadrature(
        forward: float, normal_volatility: float, expiry: float,
        discount_factor: float, payoff: Callable[[float], float], *,
        grid_intervals: int, z_limit: float) -> float:
    """Integrate a terminal payoff under a normal forward distribution."""
    forward = _number("forward", forward)
    volatility = _number("normal volatility", normal_volatility,
                         nonnegative=True)
    expiry = _number("expiry", expiry, nonnegative=True)
    discount = _number("discount factor", discount_factor, positive=True)
    return _integrate(forward, volatility * math.sqrt(expiry), discount,
                      payoff, grid_intervals, z_limit, lognormal=False)
