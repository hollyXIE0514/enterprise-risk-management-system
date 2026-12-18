"""Immediate fixed-barrier first-touch rebate under flat lognormal diffusion.

The first passage density is integrated against a flat discount rate. This
cash flow is separate from expiry-paid knock-in/out rebates. Prior touches
are assumed to have already paid and therefore have no future rebate value.
"""

from __future__ import annotations

import math

from .pricing_analytic import _number


def price_continuous_first_touch_rebate(
        *, initial_level: float, barrier: float, direction: str,
        volatility: float, drift_rate: float, maturity: float,
        discount_rate: float, rebate: float, prior_hit: bool,
        inclusive: bool, steps: int) -> float:
    """Return PV of a rebate paid at first continuous touch before expiry.

    ``drift_rate`` is the supplied risk-neutral drift of the level, rather
    than its log. An even Simpson grid is caller-controlled for convergence
    checks; the result is not itself an independently validated quote.
    """
    initial_level = _number("initial_level", initial_level, positive=True)
    barrier = _number("barrier", barrier, positive=True)
    volatility = _number("volatility", volatility, nonnegative=True)
    drift_rate = _number("drift_rate", drift_rate)
    maturity = _number("maturity", maturity, nonnegative=True)
    discount_rate = _number("discount_rate", discount_rate)
    rebate = _number("rebate", rebate, nonnegative=True)
    if (direction not in ("UP", "DOWN") or type(prior_hit) is not bool or
            type(inclusive) is not bool or type(steps) is not int or
            steps < 4 or steps % 2):
        raise ValueError("explicit barrier rules and even Simpson grid required")
    if prior_hit or rebate == 0:
        return 0.0
    if direction == "UP":
        distance = math.log(barrier) - math.log(initial_level)
        signed_drift = drift_rate - 0.5 * volatility ** 2
    else:
        distance = math.log(initial_level) - math.log(barrier)
        signed_drift = -drift_rate + 0.5 * volatility ** 2
    if distance < 0 or distance == 0 and (inclusive or volatility > 0):
        return rebate
    if maturity == 0:
        return 0.0
    if volatility == 0:
        if signed_drift <= 0:
            return 0.0
        hit_time = distance / signed_drift
        if hit_time > maturity:
            return 0.0
        return _number("rebate present value",
                       rebate * math.exp(-discount_rate * hit_time),
                       nonnegative=True)
    if distance == 0:
        return rebate if signed_drift > 0 else 0.0
    width = maturity / steps
    if width <= 0:
        raise ValueError("integration time step underflow")
    log_scale = (math.log(distance) - math.log(volatility) -
                 0.5 * math.log(2 * math.pi))
    terms = []
    for index in range(1, steps + 1):
        time = width * index
        exponent = (log_scale - 1.5 * math.log(time) -
                    (distance - signed_drift * time) ** 2 /
                    (2 * volatility ** 2 * time) - discount_rate * time)
        if exponent > 709:
            raise ValueError("first-touch integral exceeds finite range")
        density = math.exp(exponent)
        weight = 1 if index == steps else 4 if index % 2 else 2
        terms.append(weight * density)
    result = rebate * width / 3 * math.fsum(terms)
    return _number("rebate present value", result, nonnegative=True)
