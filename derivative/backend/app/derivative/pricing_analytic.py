"""Pure European option formulas; callers supply every parameter explicitly.

These functions do not fetch market data, calibrate volatility, or enable a
product route. Price units follow the supplied underlying and strike units.
"""

from __future__ import annotations

import math


def _number(name: str, value: object, *, positive: bool = False,
            nonnegative: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    try:
        result = float(value)
    except (OverflowError, ValueError):
        raise ValueError(f"{name} must be a finite number") from None
    if not math.isfinite(result) or (positive and result <= 0) or (
            nonnegative and result < 0):
        raise ValueError(f"{name} is outside its model domain")
    return result


def _right(right: str) -> int:
    if right == "CALL":
        return 1
    if right == "PUT":
        return -1
    raise ValueError("right must be CALL or PUT")


def _cdf(x: float) -> float:
    return 0.5 * math.erfc(-x / math.sqrt(2))


def _pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2 * math.pi)


def _price(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("option price is not finite")
    return max(0.0, value)


def price_black76(forward: float, strike: float, volatility: float,
                  time_to_expiry: float, discount_factor: float,
                  right: str) -> float:
    """European option on a lognormal commodity future or forward.

    Volatility is annualized lognormal volatility; expiry is in years.
    ``discount_factor`` discounts from payoff date to valuation date.
    """
    sign = _right(right)
    forward = _number("forward", forward, positive=True)
    strike = _number("strike", strike, positive=True)
    volatility = _number("volatility", volatility, nonnegative=True)
    time_to_expiry = _number("time_to_expiry", time_to_expiry, nonnegative=True)
    discount_factor = _number("discount_factor", discount_factor, positive=True)
    scale = volatility * math.sqrt(time_to_expiry)
    if not math.isfinite(scale):
        raise ValueError("total volatility is not finite")
    if scale == 0:
        return _price(discount_factor * max(sign * (forward - strike), 0.0))
    if forward == strike:
        return _price(discount_factor * forward *
                      math.erf(scale / (2 * math.sqrt(2))))
    log_moneyness = (math.log1p((forward - strike) / strike)
                     if 0.5 * strike < forward < 1.5 * strike
                     else math.log(forward) - math.log(strike))
    if scale < 1e-5:
        midpoint = log_moneyness / scale
        density = _pdf(midpoint)
        cdf_difference = (0.0 if density == 0 else
                          scale * density *
                          (1 + (midpoint * midpoint - 1) * scale * scale / 24))
        if sign == 1:
            value = discount_factor * ((forward - strike) *
                                       _cdf(midpoint - scale / 2) +
                                       forward * cdf_difference)
        else:
            value = discount_factor * ((strike - forward) *
                                       _cdf(-midpoint - scale / 2) +
                                       strike * cdf_difference)
        return _price(value)
    d1 = log_moneyness / scale + 0.5 * scale
    d2 = d1 - scale
    if sign == 1:
        value = discount_factor * (forward * _cdf(d1) - strike * _cdf(d2))
    else:
        value = discount_factor * (strike * _cdf(-d2) - forward * _cdf(-d1))
    return _price(value)


def price_bachelier(forward: float, strike: float, normal_volatility: float,
                    time_to_expiry: float, discount_factor: float,
                    right: str) -> float:
    """European option under a normal forward model, including negative prices.

    ``normal_volatility`` has underlying-price units per square-root year.
    """
    sign = _right(right)
    forward = _number("forward", forward)
    strike = _number("strike", strike)
    normal_volatility = _number("normal_volatility", normal_volatility,
                                nonnegative=True)
    time_to_expiry = _number("time_to_expiry", time_to_expiry, nonnegative=True)
    discount_factor = _number("discount_factor", discount_factor, positive=True)
    scale = normal_volatility * math.sqrt(time_to_expiry)
    if not math.isfinite(scale):
        raise ValueError("total normal volatility is not finite")
    if scale == 0:
        return _price(discount_factor * max(sign * (forward - strike), 0.0))
    d = (forward - strike) / scale
    value = discount_factor * (sign * (forward - strike) * _cdf(sign * d) +
                               scale * _pdf(d))
    return _price(value)


def price_spot_gbm(spot: float, strike: float, discount_rate: float,
                   carry_rate: float, volatility: float,
                   time_to_expiry: float, right: str) -> float:
    """European spot option with an explicitly supplied continuous carry rate.

    Risk-neutral spot drift is ``discount_rate - carry_rate``. The caller
    must derive carry, including any commodity convenience yield or storage
    assumptions, from verified inputs; this function supplies no defaults.
    """
    spot = _number("spot", spot, positive=True)
    strike = _number("strike", strike, positive=True)
    discount_rate = _number("discount_rate", discount_rate)
    carry_rate = _number("carry_rate", carry_rate)
    volatility = _number("volatility", volatility, nonnegative=True)
    time_to_expiry = _number("time_to_expiry", time_to_expiry, nonnegative=True)
    _right(right)
    try:
        forward = spot * math.exp((discount_rate - carry_rate) * time_to_expiry)
        discount_factor = math.exp(-discount_rate * time_to_expiry)
    except OverflowError:
        raise ValueError("spot model forward or discount is outside finite range") from None
    return price_black76(forward, strike, volatility, time_to_expiry,
                         discount_factor, right)
