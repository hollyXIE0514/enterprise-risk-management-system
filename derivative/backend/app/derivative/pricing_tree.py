"""Recombining binomial tree for explicit European, American, Bermudan grids."""

from __future__ import annotations

import math
from collections.abc import Sequence

from .pricing_analytic import _number, _right


def price_binomial_option(underlying: float, strike: float,
                          discount_rate: float, drift_rate: float,
                          volatility: float, time_to_expiry: float,
                          right: str, exercise_style: str, *, steps: int,
                          exercise_steps: Sequence[int] = ()) -> float:
    """Price on a constant-rate lognormal tree with a declared exercise grid.

    ``drift_rate`` is the risk-neutral underlying drift: zero for a
    futures-price model; a separately verified net carry for spot.
    Bermudan exercise dates must map exactly onto integer tree steps.
    """
    underlying = _number("underlying", underlying, positive=True)
    strike = _number("strike", strike, positive=True)
    discount_rate = _number("discount_rate", discount_rate)
    drift_rate = _number("drift_rate", drift_rate)
    volatility = _number("volatility", volatility, nonnegative=True)
    time_to_expiry = _number("time_to_expiry", time_to_expiry, nonnegative=True)
    sign = _right(right)
    if type(steps) is not int or steps <= 0:
        raise ValueError("steps must be a positive integer")
    if exercise_style not in ("EUROPEAN", "AMERICAN", "BERMUDAN"):
        raise ValueError("unknown exercise style")
    if not isinstance(exercise_steps, (tuple, list)) or any(
            type(step) is not int or step < 0 or step > steps
            for step in exercise_steps):
        raise ValueError("invalid exercise grid")
    if (exercise_style == "BERMUDAN" and
            (not exercise_steps or tuple(exercise_steps) !=
             tuple(sorted(set(exercise_steps))))):
        raise ValueError("Bermudan exercise steps must be unique and ordered")
    if exercise_style != "BERMUDAN" and exercise_steps:
        raise ValueError("exercise steps apply only to Bermudan options")
    if time_to_expiry == 0:
        return max(sign * (underlying - strike), 0.0)

    dt = time_to_expiry / steps
    try:
        discount = math.exp(-discount_rate * dt)
        growth = math.exp(drift_rate * dt)
    except OverflowError:
        raise ValueError("tree rates exceed finite range") from None
    if not math.isfinite(discount) or discount <= 0:
        raise ValueError("tree discount factor is outside finite range")
    allowed = set(exercise_steps) if exercise_style == "BERMUDAN" else set()
    if volatility == 0:
        values = []
        for index in range(steps + 1):
            if (index == steps or exercise_style == "AMERICAN" or
                    (exercise_style == "BERMUDAN" and index in allowed)):
                try:
                    level = underlying * math.exp(drift_rate * index * dt)
                    present_value = math.exp(-discount_rate * index * dt) * max(
                        sign * (level - strike), 0.0)
                except OverflowError:
                    raise ValueError("deterministic tree path exceeds finite range") from None
                values.append(present_value)
        result = max(values)
        if not math.isfinite(result):
            raise ValueError("tree price is not finite")
        return result

    width = volatility * math.sqrt(dt)
    try:
        up = math.exp(width)
        down = 1 / up
    except OverflowError:
        raise ValueError("tree volatility exceeds finite range") from None
    if not (math.isfinite(up) and up > down):
        raise ValueError("tree volatility is below numerical resolution")
    probability = (growth - down) / (up - down)
    if not math.isfinite(probability) or not 0 <= probability <= 1:
        raise ValueError("tree risk-neutral probability is outside [0, 1]")

    try:
        node_values = [max(sign * (underlying * math.exp((2 * index - steps) * width)
                                   - strike), 0.0)
                       for index in range(steps + 1)]
        for level in range(steps - 1, -1, -1):
            exercise_now = (exercise_style == "AMERICAN" or
                            (exercise_style == "BERMUDAN" and level in allowed))
            for index in range(level + 1):
                continuation = discount * (probability * node_values[index + 1] +
                                           (1 - probability) * node_values[index])
                if exercise_now:
                    intrinsic = max(sign * (underlying * math.exp((2 * index - level)
                                                                * width) - strike), 0.0)
                    node_values[index] = max(intrinsic, continuation)
                else:
                    node_values[index] = continuation
    except OverflowError:
        raise ValueError("tree node exceeds finite range") from None
    result = node_values[0]
    if not math.isfinite(result):
        raise ValueError("tree price is not finite")
    return max(result, 0.0)
