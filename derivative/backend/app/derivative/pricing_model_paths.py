"""Uncalibrated local-volatility and two-factor commodity path kernels.

Callers must supply code-owned payoffs/local-volatility rules and checked
market parameters. These functions do not fetch, fit, or assert market data.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence

from .pricing_analytic import _number
from .pricing_path import PathPrice, _summarize, _time_grid


def _controls(discount_factor: float, payoff: Callable,
              paths: int, seed: int) -> float:
    discount = _number("discount factor", discount_factor, positive=True)
    if type(paths) is not int or paths < 2 or type(seed) is not int or not callable(payoff):
        raise ValueError("path count, integer seed and code-owned payoff required")
    return discount


def price_local_vol_paths(
        initial_level: float, drift_rate: float,
        local_volatility: Callable[[float, float], float],
        time_grid: Sequence[float], discount_factor: float,
        payoff: Callable[[Sequence[float]], float], *, paths: int,
        seed: int) -> PathPrice:
    """Log-Euler paths using local volatility at each left endpoint."""
    initial = _number("initial level", initial_level, positive=True)
    drift = _number("drift rate", drift_rate)
    grid = _time_grid(time_grid)
    discount = _controls(discount_factor, payoff, paths, seed)
    if not callable(local_volatility):
        raise ValueError("code-owned local volatility rule required")
    rng = random.Random(seed)
    discounted = []
    for _ in range(paths):
        levels = [initial]
        for left, right in zip(grid, grid[1:]):
            dt = right - left
            sigma = _number("local volatility", local_volatility(left, levels[-1]),
                            nonnegative=True)
            shock = 0 if sigma == 0 else rng.gauss(0, 1)
            try:
                next_level = levels[-1] * math.exp(
                    (drift - .5 * sigma * sigma) * dt +
                    sigma * math.sqrt(dt) * shock)
            except OverflowError:
                raise ValueError("local-volatility level exceeds finite range") from None
            if not math.isfinite(next_level) or next_level <= 0:
                raise ValueError("local-volatility level outside positive domain")
            levels.append(next_level)
        cash = _number("path payoff", payoff(tuple(levels)))
        discounted.append(discount * cash)
    return _summarize(discounted, paths, seed)


def _ou_integral(kappa: float, time: float, factor: float) -> float:
    scaled_time = kappa * time
    if scaled_time < 1e-8:
        return time * (1 - factor * scaled_time / 2)
    return -math.expm1(-factor * scaled_time) / kappa / factor


def price_two_factor_paths(
        forward_levels: Sequence[float], time_grid: Sequence[float],
        mean_reversion: float, short_volatility: float,
        long_volatility: float, correlation: float,
        discount_factor: float, payoff: Callable[[Sequence[float]], float],
        *, paths: int, seed: int) -> PathPrice:
    """Exact OU/Brownian factor steps with each supplied forward mean matched.

    The log level is log F(t) + short factor + long factor - variance(t)/2.
    Correlated factor increments are jointly Gaussian. This is a specific
    two-factor model, not a claim that commodity factors were calibrated.
    """
    grid = _time_grid(time_grid)
    if not isinstance(forward_levels, (list, tuple)) or len(forward_levels) != len(grid):
        raise ValueError("one forward level is required at each grid date")
    forwards = tuple(_number("forward level", value, positive=True)
                     for value in forward_levels)
    kappa = _number("mean reversion", mean_reversion, nonnegative=True)
    short_sigma = _number("short factor volatility", short_volatility,
                          nonnegative=True)
    long_sigma = _number("long factor volatility", long_volatility,
                         nonnegative=True)
    rho = _number("factor correlation", correlation)
    if not -1 <= rho <= 1:
        raise ValueError("factor correlation must be in [-1, 1]")
    discount = _controls(discount_factor, payoff, paths, seed)
    rng = random.Random(seed)
    discounted = []
    for _ in range(paths):
        x = y = 0.0
        levels = [forwards[0]]
        for i, (left, right) in enumerate(zip(grid, grid[1:])):
            dt = right - left
            decay = math.exp(-kappa * dt)
            var_x = short_sigma ** 2 * _ou_integral(kappa, dt, 2)
            var_y = long_sigma ** 2 * dt
            cov_xy = (rho * short_sigma * long_sigma *
                      _ou_integral(kappa, dt, 1))
            z1 = rng.gauss(0, 1)
            z2 = rng.gauss(0, 1)
            if var_x > 0:
                x = decay * x + math.sqrt(var_x) * z1
                residual = var_y - cov_xy * cov_xy / var_x
                if residual < -1e-12 * max(1, var_y):
                    raise ValueError("factor covariance is not positive semidefinite")
                y += cov_xy / math.sqrt(var_x) * z1 + math.sqrt(
                    max(0, residual)) * z2
            else:
                x = decay * x
                y += math.sqrt(var_y) * z2
            horizon = right
            total_variance = (short_sigma ** 2 * _ou_integral(kappa, horizon, 2) +
                              long_sigma ** 2 * horizon +
                              2 * rho * short_sigma * long_sigma *
                              _ou_integral(kappa, horizon, 1))
            if total_variance < -1e-12:
                raise ValueError("two-factor total variance is negative")
            try:
                level = forwards[i + 1] * math.exp(
                    x + y - .5 * max(0, total_variance))
            except OverflowError:
                raise ValueError("two-factor level exceeds finite range") from None
            if not math.isfinite(level) or level <= 0:
                raise ValueError("two-factor level outside positive domain")
            levels.append(level)
        cash = _number("path payoff", payoff(tuple(levels)))
        discounted.append(discount * cash)
    return _summarize(discounted, paths, seed)
