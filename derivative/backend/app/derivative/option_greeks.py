"""Named vanilla forward Greeks and explicitly keyed bucket repricing.

Theta is negative derivative with respect to time-to-expiry while holding
forward and discount factor fixed. It excludes curve roll, funding and carry.
Vega is per 1.0 absolute volatility unit, not per volatility percentage point.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from .pricing_analytic import _cdf, _number, _pdf, _right, price_bachelier, price_black76
from .sensitivities import Sensitivity, finite_difference


@dataclass(frozen=True)
class VanillaGreeks:
    price: float
    delta: float
    gamma: float
    vega: float
    theta: float


def black76_greeks(forward: float, strike: float, volatility: float,
                   time_to_expiry: float, discount_factor: float,
                   right: str) -> VanillaGreeks:
    """Analytic Greeks for a positive-forward European vanilla option."""
    sign = _right(right)
    fwd = _number("forward", forward, positive=True)
    k = _number("strike", strike, positive=True)
    sigma = _number("volatility", volatility, positive=True)
    expiry = _number("time_to_expiry", time_to_expiry, positive=True)
    discount = _number("discount_factor", discount_factor, positive=True)
    root = math.sqrt(expiry)
    scale = sigma * root
    d1 = ((math.log(fwd) - math.log(k)) + .5 * scale * scale) / scale
    density = _pdf(d1)
    delta = discount * sign * _cdf(sign * d1)
    gamma = discount * density / (fwd * scale)
    vega = discount * fwd * density * root
    theta = -discount * fwd * density * sigma / (2 * root)
    price = price_black76(fwd, k, sigma, expiry, discount, right)
    return VanillaGreeks(*(_number("analytic Greek", x) for x in
                           (price, delta, gamma, vega, theta)))


def bachelier_greeks(forward: float, strike: float, normal_volatility: float,
                     time_to_expiry: float, discount_factor: float,
                     right: str) -> VanillaGreeks:
    """Analytic Greeks for a normal-forward European vanilla option."""
    sign = _right(right)
    fwd = _number("forward", forward)
    k = _number("strike", strike)
    sigma = _number("normal_volatility", normal_volatility, positive=True)
    expiry = _number("time_to_expiry", time_to_expiry, positive=True)
    discount = _number("discount_factor", discount_factor, positive=True)
    root = math.sqrt(expiry)
    scale = sigma * root
    d = (fwd - k) / scale
    density = _pdf(d)
    delta = discount * sign * _cdf(sign * d)
    gamma = discount * density / scale
    vega = discount * density * root
    theta = -discount * sigma * density / (2 * root)
    price = price_bachelier(fwd, k, sigma, expiry, discount, right)
    return VanillaGreeks(*(_number("analytic Greek", x) for x in
                           (price, delta, gamma, vega, theta)))


def bucket_reprice(
    pricer: Callable[[Mapping[str, float]], float],
    factors: Mapping[str, float], bumps: Mapping[str, float], *,
    schemes: Mapping[str, str] | None = None,
) -> dict[str, Sensitivity]:
    """Bump each named curve/surface/basis bucket independently."""
    if (not isinstance(factors, Mapping) or not factors or
            not isinstance(bumps, Mapping) or set(bumps) != set(factors) or
            schemes is not None and (not isinstance(schemes, Mapping) or
                                     not set(schemes) <= set(factors))):
        raise ValueError("one explicit bump per factor bucket is required")
    return {name: finite_difference(pricer, factors, name, bumps[name],
                                    scheme=(schemes or {}).get(name, "CENTRAL"))
            for name in factors}
