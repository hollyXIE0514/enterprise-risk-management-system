"""计量层：按套期类型计算有效部分、无效部分、储备与账面调整。

口径：
- 现金流量套期：储备 = 符号(工具变动) × min(|工具变动|, |项目现值变动|)
- 公允价值套期：不形成储备，无效部分 = 工具损益 + 被套期项目损益
- 境外净投资套期：与现金流量套期同构，计入外币报表折算差额
- 套期成本：拆分远期要素/期权时间价值时，被排除部分单独计入其他综合收益
"""

from __future__ import annotations

from decimal import Decimal

from .models import (
    HedgeRelation,
    HedgeType,
    Measurement,
    Valuation,
    money,
    ratio,
)


def _offset(base: Decimal, hedged: Decimal) -> Decimal:
    if base == 0 or hedged == 0:
        return Decimal("0.0000")
    return ratio(min(abs(base), abs(hedged)) / max(abs(base), abs(hedged)))


def measure(relation: HedgeRelation, valuation: Valuation) -> Measurement:
    rel = relation
    fv = valuation.instrument_fv
    pv = valuation.hedged_pv

    if rel.type is HedgeType.FAIR_VALUE:
        ineffective = money(fv + pv)
        return Measurement(
            instrument_pnl=money(fv),
            hedged_pnl=money(pv),
            deferred_oci=Decimal("0.00"),
            ineffective_pnl=ineffective,
            offset=_offset(fv, pv),
            carrying_adjustment=money(pv),
            notes=("被套期项目按公允价值变动调整账面价值，差额计入当期损益",),
        )

    deferred = Decimal("0.00")
    cost_of_hedging = Decimal("0.00")
    notes: list[str] = []
    base = fv

    if rel.cost_of_hedging and valuation.spot_component is not None:
        base = valuation.spot_component
        cost_of_hedging = money(fv - base)
        notes.append(f"拆分套期成本：即期要素 {base}，远期要素 {cost_of_hedging}")
    elif rel.cost_of_hedging:
        notes.append("已选择拆分套期成本，但未提供即期要素，按总额计量")

    if base * pv < 0:
        sign = Decimal("1") if base > 0 else Decimal("-1")
        deferred = money(sign * min(abs(base), abs(pv)))
    else:
        deferred = Decimal("0.00")
        if base != 0 and pv != 0:
            notes.append("工具与项目同向变动，无可递延的有效部分")

    ineffective = money(base - deferred)
    offset = _offset(base, pv)

    if rel.type is HedgeType.NET_INVESTMENT:
        notes.append("有效部分计入外币报表折算差额，处置境外经营时转出")

    return Measurement(
        instrument_pnl=money(fv),
        hedged_pnl=money(pv),
        deferred_oci=deferred,
        ineffective_pnl=ineffective,
        offset=offset,
        carrying_adjustment=Decimal("0.00"),
        cost_of_hedging_oci=cost_of_hedging,
        notes=tuple(notes),
    )
