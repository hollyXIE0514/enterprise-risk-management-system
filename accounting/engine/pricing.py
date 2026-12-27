"""定价层：把市场数据换算成套期工具与被套期项目的公允价值变动。

只覆盖三类最常见的工具：
- 外汇远期：按远期汇率与合约汇率的差额
- 商品期货：按开仓价与市价的差额
- 利率互换：按固定利率与市场固定利率的差额乘以年金因子

口径说明：
- 工具价值用“合约价 − 市场价”（卖出）或“市场价 − 合约价”（买入）
- 被套期项目按即期价格变动计量，收汇为正、付汇为负
- 年金因子是简化处理，正式版应按曲线逐期折现
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .models import HedgeInstrument, HedgeRelation, HedgeType, InstrumentKind, RiskType, money
from .options import price_option


@dataclass(frozen=True)
class MarketData:
    as_of: date
    fx_spot: dict[str, Decimal]
    fx_forward: dict[str, Decimal]
    commodity: dict[str, Decimal]
    rates: dict[str, Decimal]

    @classmethod
    def from_dict(cls, data: dict) -> "MarketData":
        return cls(
            as_of=date.fromisoformat(data["as_of"]),
            fx_spot={k: Decimal(str(v)) for k, v in data.get("fx_spot", {}).items()},
            fx_forward={k: Decimal(str(v)) for k, v in data.get("fx_forward", {}).items()},
            commodity={k: Decimal(str(v)) for k, v in data.get("commodity", {}).items()},
            rates={k: Decimal(str(v)) for k, v in data.get("rates", {}).items()},
        )


def _d(value) -> Decimal:
    return Decimal(str(value))


def _pair(relation: HedgeRelation) -> str:
    return f"{relation.hedged.currency}/CNY"


def value_fx_forward(relation: HedgeRelation, market: MarketData) -> tuple[Decimal, Decimal]:
    instrument = relation.instrument
    terms = instrument.terms
    pair = _pair(relation)
    if pair not in market.fx_forward or pair not in market.fx_spot:
        raise ValueError(f"缺少 {pair} 的市场数据")

    if "contract_rate" not in terms or "inception_spot" not in terms:
        raise ValueError("缺少远期合约条款：contract_rate 或 inception_spot")
    contract = _d(terms["contract_rate"])
    forward = market.fx_forward[pair]
    notional = instrument.notional
    direction = terms.get("direction", "sell")
    diff = contract - forward if direction == "sell" else forward - contract
    instrument_value = money(notional * diff)

    inception = _d(terms["inception_spot"])
    spot_diff = market.fx_spot[pair] - inception
    if terms.get("hedged_direction", "inflow") == "outflow":
        spot_diff = -spot_diff
    hedged_value = money(relation.hedged.notional * spot_diff)
    return instrument_value, hedged_value


def value_futures(relation: HedgeRelation, market: MarketData) -> tuple[Decimal, Decimal]:
    terms = relation.instrument.terms
    spot_key = terms.get("spot_key", relation.hedged.ref)
    futures_key = terms.get("futures_key", spot_key)
    if spot_key not in market.commodity or futures_key not in market.commodity:
        raise ValueError(f"缺少 {spot_key} / {futures_key} 的行情")

    if "entry_price" not in terms:
        raise ValueError("缺少期货合约条款：entry_price")
    entry = _d(terms["entry_price"])
    futures = market.commodity[futures_key]
    multiplier = _d(terms.get("multiplier", "1"))
    direction = terms.get("direction", "short")
    diff = entry - futures if direction == "short" else futures - entry
    instrument_value = money(diff * relation.instrument.notional * multiplier)

    inception = _d(terms.get("inception_price", entry))
    hedged_value = money((market.commodity[spot_key] - inception) * relation.hedged.notional)
    return instrument_value, hedged_value


def value_swap(relation: HedgeRelation, market: MarketData) -> tuple[Decimal, Decimal]:
    terms = relation.instrument.terms
    key = terms.get("rate_key", "CNY-3Y")
    if key not in market.rates:
        raise ValueError(f"缺少 {key} 的利率数据")

    if "contract_rate" not in terms:
        raise ValueError("缺少互换合约条款：contract_rate")
    contract = _d(terms["contract_rate"])
    delta = market.rates[key] - contract
    notional = relation.instrument.notional
    instrument_value = money(notional * delta * _d(terms.get("annuity_swap", "1")))
    hedged_value = money(-relation.hedged.notional * delta * _d(terms.get("annuity_loan", "1")))
    return instrument_value, hedged_value


def value_option(relation: HedgeRelation, market: MarketData) -> tuple[Decimal, Decimal]:
    """简化欧式期权估值：价格变化 + 标的现货变化。"""
    terms = relation.instrument.terms
    pair = _pair(relation)
    if relation.hedged.risk is RiskType.FX:
        if pair not in market.fx_spot:
            raise ValueError(f"缺少 {pair} 的即期行情")
        spot = market.fx_spot[pair]
    elif relation.hedged.risk is RiskType.COMMODITY:
        key = terms.get("spot_key", relation.hedged.ref)
        if key not in market.commodity:
            raise ValueError(f"缺少 {key} 的行情")
        spot = market.commodity[key]
    else:
        raise ValueError("期权估值目前只支持外汇或商品标的")

    required = ("strike", "volatility", "risk_free_rate", "inception_spot", "initial_option_price")
    missing = [k for k in required if k not in terms]
    if missing:
        raise ValueError("缺少期权条款：" + "、".join(missing))
    years = (relation.instrument.end - market.as_of).days / 365.0
    if years <= 0:
        raise ValueError("期权已到期")
    position = terms.get("position") or ("short" if relation.instrument.is_written_option else "long")
    result = price_option(terms.get("option_type", "call"), float(spot),
                          float(_d(terms["strike"])), years, float(_d(terms["risk_free_rate"])),
                          float(_d(terms["volatility"])), position)
    current = _d(result["price"])
    initial = _d(terms["initial_option_price"])
    multiplier = _d(terms.get("multiplier", "1"))
    instrument_value = money((current - initial) * relation.instrument.notional * multiplier)

    inception = _d(terms["inception_spot"])
    spot_diff = spot - inception
    if terms.get("hedged_direction", "inflow") == "outflow":
        spot_diff = -spot_diff
    hedged_value = money(relation.hedged.notional * spot_diff)
    return instrument_value, hedged_value


def revalue(relation: HedgeRelation, market: MarketData) -> tuple[Decimal, Decimal]:
    """返回 (工具公允价值变动, 被套期项目公允价值变动)。"""
    kind = relation.instrument.kind
    risk = relation.hedged.risk

    if kind is InstrumentKind.FORWARD and risk is RiskType.FX:
        return value_fx_forward(relation, market)
    if kind is InstrumentKind.FUTURES and risk is RiskType.COMMODITY:
        return value_futures(relation, market)
    if kind is InstrumentKind.SWAP and risk is RiskType.INTEREST_RATE:
        return value_swap(relation, market)
    if kind is InstrumentKind.OPTION:
        return value_option(relation, market)

    raise ValueError(f"{kind.label} + {risk.label} 暂未接入曲线估值，请使用录入估值")
