"""情景与压力测试：对行情做平移，观察套期储备和无效部分的变化。"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

from .pricing import MarketData

SCENARIOS = [
    {"code": "base", "label": "基准", "description": "不改行情，按当前曲线重算", "fx": 0.0, "commodity": 0.0, "rateBps": 0},
    {"code": "fx_up", "label": "外币升值 5%", "description": "USD/CNY、EUR/CNY 即期与远期同时 +5%", "fx": 0.05, "commodity": 0.0, "rateBps": 0},
    {"code": "fx_down", "label": "外币贬值 5%", "description": "USD/CNY、EUR/CNY 即期与远期同时 -5%", "fx": -0.05, "commodity": 0.0, "rateBps": 0},
    {"code": "commodity_up", "label": "商品价格 +10%", "description": "商品现货与期货价格同时 +10%", "fx": 0.0, "commodity": 0.10, "rateBps": 0},
    {"code": "commodity_down", "label": "商品价格 -10%", "description": "商品现货与期货价格同时 -10%", "fx": 0.0, "commodity": -0.10, "rateBps": 0},
    {"code": "rate_up", "label": "利率 +100bp", "description": "所有利率曲线平行上移 100 个基点", "fx": 0.0, "commodity": 0.0, "rateBps": 100},
    {"code": "stress", "label": "组合压力", "description": "外币 +5%、商品 -10%、利率 +100bp", "fx": 0.05, "commodity": -0.10, "rateBps": 100},
]


def scenario(code: str) -> dict:
    for item in SCENARIOS:
        if item["code"] == code:
            return dict(item)
    raise ValueError(f"未知情景：{code}")


def shock_market(market: MarketData, fx: float = 0.0, commodity: float = 0.0, rate_bps: float = 0.0) -> MarketData:
    factor = Decimal(str(1.0 + float(fx)))
    commodity_factor = Decimal(str(1.0 + float(commodity)))
    rate_delta = Decimal(str(float(rate_bps) / 10000.0))
    return replace(
        market,
        fx_spot={k: v * factor for k, v in market.fx_spot.items()},
        fx_forward={k: v * factor for k, v in market.fx_forward.items()},
        commodity={k: v * commodity_factor for k, v in market.commodity.items()},
        rates={k: v + rate_delta for k, v in market.rates.items()},
    )
