"""把上游结构化期权条款转成档案页可读的「价格条款」文字。"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

_SIDE = {"LONG": "买入", "SHORT": "卖出"}
_RIGHT = {"CALL": "看涨", "PUT": "看跌"}
_EXERCISE = {"EUROPEAN": "欧式", "AMERICAN": "美式", "BERMUDAN": "百慕大式", "BERMUDA": "百慕大式"}
_BARRIER = {
    "DOWN_IN": "向下敲入", "UP_IN": "向上敲入",
    "DOWN_OUT": "向下敲出", "UP_OUT": "向上敲出",
}


def _amount(value) -> str:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return str(value)
    return f"{number:,.2f}".rstrip("0").rstrip(".")


def _component_text(component: dict) -> str:
    side = _SIDE.get(str(component.get("side") or "").upper(), "")
    right = _RIGHT.get(str(component.get("right") or "").upper(), "")
    bits: list[str] = []
    if side or right:
        bits.append((side + right) or right)
    strike = component.get("strike_cny_per_tonne")
    if strike is not None:
        bits.append(f"行权价 {_amount(strike)} 元/吨")
    barrier = component.get("barrier_cny_per_tonne")
    if barrier is not None:
        barrier_type = _BARRIER.get(str(component.get("barrier_type") or "").upper(), "")
        bits.append(f"{barrier_type}障碍价 {_amount(barrier)} 元/吨")
    premium = component.get("premium_per_tonne")
    if premium is not None:
        try:
            premium = abs(Decimal(str(premium)))
        except (InvalidOperation, TypeError, ValueError):
            pass
        bits.append(f"权利金 {_amount(premium)} 元/吨")
    return " · ".join(bits)


def price_summary(terms: dict | None) -> str:
    """优先保留上游给出的 price；没有时汇总期权组件的关键条款。"""
    terms = terms or {}
    explicit = str(terms.get("price") or "").strip()
    if explicit:
        return explicit
    components = terms.get("components") or []
    if not isinstance(components, list) or not components:
        return ""
    components = [c for c in components if isinstance(c, dict)]
    if not components:
        return ""
    parts = [text for text in (_component_text(c) for c in components) if text]
    if not parts:
        return ""

    tail: list[str] = []
    if len(components) > 1:
        quantities = [c.get("quantity_tonnes") for c in components]
        premia = [c.get("premium_per_tonne") for c in components]
        try:
            net_total = sum(Decimal(str(p)) * Decimal(str(q)) for p, q in zip(premia, quantities))
            if all(q not in (None, "") for q in quantities):
                net_text = f"净权利金 {_amount(abs(net_total))} 元"
                if len({str(q) for q in quantities}) == 1 and Decimal(str(quantities[0])) != 0:
                    net_text += f"（{_amount(abs(net_total) / Decimal(str(quantities[0])))} 元/吨）"
                tail.append(net_text)
        except (InvalidOperation, TypeError, ValueError):
            pass
    elif components[0].get("quantity_tonnes") is not None and components[0].get("premium_per_tonne") is not None:
        try:
            total = abs(Decimal(str(components[0]["premium_per_tonne"])) * Decimal(str(components[0]["quantity_tonnes"])))
            if total:
                tail.append(f"权利金合计 {_amount(total)} 元")
        except (InvalidOperation, TypeError, ValueError):
            pass

    style_codes = {str(c.get("exercise_style") or "").upper() for c in components if c.get("exercise_style")}
    if len(style_codes) == 1:
        tail.append(_EXERCISE.get(next(iter(style_codes)), next(iter(style_codes))))

    return "；".join(parts + tail)


def compact_components(terms: dict | None) -> list[dict]:
    """保留可复用的期权要素，不把上游波动率/Greeks 整包写入关系档案。"""
    out = []
    for c in (terms or {}).get("components") or []:
        if not isinstance(c, dict):
            continue
        item = {k: c.get(k) for k in (
            "product", "side", "right", "quantity_tonnes", "strike_cny_per_tonne",
            "barrier_type", "barrier_cny_per_tonne", "premium_per_tonne", "exercise_style",
        ) if c.get(k) is not None}
        if item:
            out.append(item)
    return out
