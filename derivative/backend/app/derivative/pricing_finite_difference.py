"""Explicit log-price finite differences for vanilla spot-GBM options.

Grid, boundaries and stability are explicit. This is a restricted numerical
method, not a generic commodity PDE solver or a calibrated market model.
"""

from __future__ import annotations

import math

from .pricing_analytic import _number, _right


def price_spot_fd(
        spot: float, strike: float, rate: float, carry_rate: float,
        volatility: float, expiry: float, right: str, exercise_style: str,
        *, price_steps: int, time_steps: int, log_width: float) -> float:
    """Roll back a stable explicit log-price grid; project American exercise."""
    spot = _number("spot", spot, positive=True)
    strike = _number("strike", strike, positive=True)
    rate = _number("rate", rate)
    carry = _number("carry rate", carry_rate)
    sigma = _number("volatility", volatility, nonnegative=True)
    expiry = _number("expiry", expiry, nonnegative=True)
    width = _number("log width", log_width, positive=True)
    sign = _right(right)
    if exercise_style not in ("EUROPEAN", "AMERICAN"):
        raise ValueError("exercise style must be EUROPEAN or AMERICAN")
    if (type(price_steps) is not int or price_steps < 4 or price_steps % 2 or
            type(time_steps) is not int or time_steps < 1):
        raise ValueError("even price grid and positive time grid required")
    intrinsic = lambda level: max(sign * (level - strike), 0.0)
    if expiry == 0:
        return intrinsic(spot)
    drift = rate - carry
    if sigma == 0:
        dates = (range(time_steps + 1) if exercise_style == "AMERICAN"
                 else (time_steps,))
        try:
            values = [math.exp(-rate * expiry * k / time_steps) *
                      intrinsic(spot * math.exp(drift * expiry * k / time_steps))
                      for k in dates]
        except OverflowError:
            raise ValueError("deterministic option value exceeds finite range") from None
        result = max(values)
        if not math.isfinite(result):
            raise ValueError("deterministic option value is not finite")
        return result
    dx = 2 * width / price_steps
    dt = expiry / time_steps
    log_drift = drift - .5 * sigma * sigma
    lower_weight = dt * (.5 * sigma * sigma / (dx * dx) - log_drift / (2 * dx))
    middle_weight = 1 - dt * (sigma * sigma / (dx * dx) + rate)
    upper_weight = dt * (.5 * sigma * sigma / (dx * dx) + log_drift / (2 * dx))
    if min(lower_weight, middle_weight, upper_weight) < 0:
        raise ValueError("explicit finite-difference grid is unstable")
    try:
        prices = [spot * math.exp(-width + i * dx)
                  for i in range(price_steps + 1)]
    except OverflowError:
        raise ValueError("finite-difference price grid exceeds finite range") from None
    if any(not math.isfinite(level) or level <= 0 for level in prices):
        raise ValueError("finite-difference price grid outside positive domain")
    values = [intrinsic(level) for level in prices]

    def boundaries(time_remaining: float) -> tuple[float, float]:
        try:
            discount_rate = math.exp(-rate * time_remaining)
            discount_carry = math.exp(-carry * time_remaining)
        except OverflowError:
            raise ValueError("finite-difference boundary exceeds finite range") from None
        if sign == 1:
            low = 0.0
            high = max(0.0, prices[-1] * discount_carry -
                       strike * discount_rate)
            if exercise_style == "AMERICAN":
                high = max(high, intrinsic(prices[-1]))
        else:
            low = max(0.0, strike * discount_rate -
                      prices[0] * discount_carry)
            high = 0.0
            if exercise_style == "AMERICAN":
                low = max(low, intrinsic(prices[0]))
        return low, high

    for step in range(1, time_steps + 1):
        updated = [0.0] * (price_steps + 1)
        updated[0], updated[-1] = boundaries(step * dt)
        for i in range(1, price_steps):
            continuation = (lower_weight * values[i - 1] +
                            middle_weight * values[i] +
                            upper_weight * values[i + 1])
            updated[i] = (max(continuation, intrinsic(prices[i]))
                          if exercise_style == "AMERICAN" else continuation)
        values = updated
    result = values[price_steps // 2]
    if not math.isfinite(result) or result < 0:
        raise ValueError("finite-difference value outside valid range")
    return result
