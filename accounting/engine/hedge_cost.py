"""套期成本拆分辅助：远期点与期权时间价值。"""

from __future__ import annotations

from decimal import Decimal

from .models import HedgeRelation, InstrumentKind, RiskType, money
from .options import price_option


def _d(value) -> Decimal:
    return Decimal(str(value))


def fx_spot_component(relation: HedgeRelation, market) -> Decimal:
    """外汇远期按即期汇率计算的即期要素。"""
    pair = f"{relation.hedged.currency}/CNY"
    if pair not in market.fx_spot:
        raise ValueError(f"缺少 {pair} 即期行情")
    terms = relation.instrument.terms
    contract = _d(terms["contract_rate"])
    spot = market.fx_spot[pair]
    direction = terms.get("direction", "sell")
    diff = contract - spot if direction == "sell" else spot - contract
    return money(relation.instrument.notional * diff)


def option_time_value(relation: HedgeRelation, market) -> Decimal:
    """欧式期权当前时间价值；需要完整期权条款。"""
    terms = relation.instrument.terms
    pair = f"{relation.hedged.currency}/CNY"
    if relation.hedged.risk is RiskType.FX:
        if pair not in market.fx_spot:
            raise ValueError(f"缺少 {pair} 即期行情")
        spot = market.fx_spot[pair]
    elif relation.hedged.risk is RiskType.COMMODITY:
        key = terms.get("spot_key", relation.hedged.ref)
        if key not in market.commodity:
            raise ValueError(f"缺少 {key} 行情")
        spot = market.commodity[key]
    else:
        raise ValueError("期权时间价值目前只支持外汇或商品")
    required = ("strike", "volatility", "risk_free_rate")
    if any(k not in terms for k in required):
        raise ValueError("缺少期权条款")
    years = (relation.instrument.end - market.as_of).days / 365.0
    result = price_option(terms.get("option_type", "call"), float(spot),
                          float(_d(terms["strike"])), years,
                          float(_d(terms["risk_free_rate"])), float(_d(terms["volatility"])))
    return money(_d(result["timeValue"]) * relation.instrument.notional
                 * _d(terms.get("multiplier", "1")))
