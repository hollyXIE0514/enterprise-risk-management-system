"""欧式期权估值：Black-Scholes 价格与 Greeks。

只做单一标的、欧式、无股息、常数波动率的标准模型；用于分析和演示，
不替代交易对手估值或独立估值。
"""

from __future__ import annotations

import math


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def price_option(option_type: str, spot: float, strike: float, years: float,
                 rate: float, volatility: float, position: str = "long") -> dict:
    """返回单份期权的价格和 Greeks。

    option_type: call / put
    position: long / short（short 时价格和 Greeks 取负）
    vega 按波动率变动 1.00 计，theta 按年化计。
    """
    kind = str(option_type or "").lower()
    if kind not in ("call", "put"):
        raise ValueError("option_type 只能是 call 或 put")
    if spot <= 0 or strike <= 0:
        raise ValueError("标的价格和执行价必须大于零")
    if years <= 0:
        raise ValueError("剩余期限必须大于零")
    if volatility <= 0:
        raise ValueError("波动率必须大于零")
    if position not in ("long", "short"):
        raise ValueError("position 只能是 long 或 short")

    s = float(spot); k = float(strike); t = float(years)
    r = float(rate); sigma = float(volatility)
    d1 = (math.log(s / k) + (r + 0.5 * sigma * sigma) * t) / (sigma * math.sqrt(t))
    d2 = d1 - sigma * math.sqrt(t)
    nd1, nd2 = _norm_cdf(d1), _norm_cdf(d2)
    pdf = _norm_pdf(d1)
    discount = math.exp(-r * t)

    if kind == "call":
        price = s * nd1 - k * discount * nd2
        delta = nd1
        theta = -s * pdf * sigma / (2 * math.sqrt(t)) - r * k * discount * nd2
        rho = k * t * discount * nd2
        intrinsic = max(s - k, 0.0)
    else:
        price = k * discount * _norm_cdf(-d2) - s * _norm_cdf(-d1)
        delta = nd1 - 1.0
        theta = -s * pdf * sigma / (2 * math.sqrt(t)) + r * k * discount * _norm_cdf(-d2)
        rho = -k * t * discount * _norm_cdf(-d2)
        intrinsic = max(k - s, 0.0)

    gamma = pdf / (s * sigma * math.sqrt(t))
    vega = s * pdf * math.sqrt(t)
    sign = 1.0 if position == "long" else -1.0
    return {
        "optionType": kind,
        "position": position,
        "price": sign * price,
        "intrinsic": sign * intrinsic,
        "timeValue": sign * (price - intrinsic),
        "delta": sign * delta,
        "gamma": sign * gamma,
        "vega": sign * vega,
        "theta": sign * theta,
        "rho": sign * rho,
        "inputs": {"spot": s, "strike": k, "years": t, "rate": r, "volatility": sigma},
        "model": "Black-Scholes European, no dividends, constant volatility",
    }
