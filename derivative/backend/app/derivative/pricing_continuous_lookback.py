"""Continuous lognormal lookback estimator using sampled bridge extrema.

The log process has caller-supplied flat drift and volatility. Each bridge
extremum is sampled conditional on its two simulated endpoints, so monitoring
is continuous within each interval. This does not cover stochastic volatility,
jumps, early exercise, nonstandard observation windows, or calibration.
"""

from __future__ import annotations

import math
import random

from .pricing_analytic import _number, _right
from .pricing_path import PathPrice, _summarize, _time_grid


def bridge_log_extremum(
        start: float, end: float, volatility: float, interval: float,
        uniform: float, kind: str) -> float:
    """Sample a Brownian-bridge log maximum or minimum by inverse CDF."""
    start = _number("start log level", start)
    end = _number("end log level", end)
    volatility = _number("volatility", volatility, nonnegative=True)
    interval = _number("interval", interval, positive=True)
    uniform = _number("uniform", uniform)
    if not 0 < uniform < 1 or kind not in ("MAX", "MIN"):
        raise ValueError("open-unit uniform and MAX or MIN are required")
    spread = math.hypot(start - end,
                        math.sqrt(-2 * volatility ** 2 * interval *
                                  math.log1p(-uniform)))
    result = (start + end + spread) / 2 if kind == "MAX" else (
        start + end - spread) / 2
    return _number("bridge log extremum", result)


def price_continuous_lookback(
        *, initial_level: float, strike: float | None, right: str,
        strike_kind: str, volatility: float, drift_rate: float,
        time_grid: tuple[float, ...], discount_factor: float,
        prior_extremum: float | None, paths: int, seed: int) -> PathPrice:
    """Price fixed or floating European lookback under continuous monitoring.

    ``prior_extremum`` must be the verified running extreme for a seasoned
    contract. A fresh contract uses ``None``. Fixed strike uses a numeric
    ``strike``; floating strike uses ``None``.
    """
    initial_level = _number("initial_level", initial_level, positive=True)
    sign = _right(right)
    if strike_kind not in ("FIXED", "FLOATING"):
        raise ValueError("strike kind must be FIXED or FLOATING")
    if strike_kind == "FIXED":
        strike = _number("strike", strike)
    elif strike is not None:
        raise ValueError("floating lookback has no fixed strike")
    volatility = _number("volatility", volatility, nonnegative=True)
    drift_rate = _number("drift_rate", drift_rate)
    discount_factor = _number("discount_factor", discount_factor, positive=True)
    grid = _time_grid(time_grid)
    if prior_extremum is not None:
        prior_extremum = _number("prior_extremum", prior_extremum, positive=True)
    if type(paths) is not int or paths < 2 or type(seed) is not int:
        raise ValueError("integer seed and at least two paths are required")
    kind = "MAX" if (strike_kind == "FIXED") == (sign == 1) else "MIN"
    rng = random.Random(seed)
    discounted = []
    for _ in range(paths):
        current = math.log(initial_level)
        extreme = current
        if prior_extremum is not None:
            previous = math.log(prior_extremum)
            extreme = max(extreme, previous) if kind == "MAX" else min(extreme, previous)
        for left, right_time in zip(grid, grid[1:]):
            interval = right_time - left
            shock = 0 if volatility == 0 else rng.gauss(0, 1)
            following = current + (drift_rate - 0.5 * volatility ** 2) * interval + (
                volatility * math.sqrt(interval) * shock)
            if not math.isfinite(following):
                raise ValueError("lognormal path is outside finite range")
            if volatility == 0:
                segment = max(current, following) if kind == "MAX" else min(current, following)
            else:
                segment = bridge_log_extremum(
                    current, following, volatility, interval, rng.random(), kind)
            extreme = max(extreme, segment) if kind == "MAX" else min(extreme, segment)
            current = following
        try:
            terminal = math.exp(current)
            observed = math.exp(extreme)
        except OverflowError:
            raise ValueError("lognormal level exceeds finite range") from None
        if not math.isfinite(terminal) or not math.isfinite(observed):
            raise ValueError("lognormal level is not finite")
        if strike_kind == "FIXED":
            payoff = max(sign * (observed - strike), 0.0)
        else:
            payoff = max(sign * (terminal - observed), 0.0)
        discounted.append(_number("discounted payoff", discount_factor * payoff))
    return _summarize(discounted, paths, seed)
