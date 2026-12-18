"""render/formatter.py：单位三铁律 + half_up 舍入 + 千分位。

v4.0 §2.2 约束 #3（三种百分数）+ §7.2 V26（ratio → ×100）。
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

from ..contracts.logical import ValueWithMeta

# 展示单位别名：把数据清单里的复杂单位收敛为一致、可读的形式
# （unit 语义字段不变，仅归一化 display_unit 的展示风格）
_UNIT_DISPLAY_ALIAS = {
    "无量纲": "",  # 保留校验元数据，正文的候选数使用语句中的量词。
    "1/(元/吨)": "(元/吨)^-1",     # 伽马：反价格，去掉 "1/" 前缀
    "元/吨 per 1%": "元/吨/%",     # 维加/罗：统一用 "/" 分隔，与 元/吨/日 一致
}


def _round_half_up(value: Decimal, precision: int) -> Decimal:
    quant = Decimal(1).scaleb(-precision)  # 10^-precision
    return value.quantize(quant, rounding=ROUND_HALF_UP)


def _group_int(s: str) -> str:
    """千分位分组（负数保留符号）。"""
    sign = ""
    if s.startswith("-"):
        sign = "-"
        s = s[1:]
    out = ""
    while len(s) > 3:
        out = "," + s[-3:] + out
        s = s[:-3]
    return sign + s + out


def _group(s: str) -> str:
    if "." in s:
        integer, frac = s.split(".", 1)
        return _group_int(integer) + "." + frac
    return _group_int(s)


def _format_plain(vm: ValueWithMeta) -> str:
    """数值部分（不含单位）：单位三铁律 + half_up + 千分位。"""
    value = vm.value
    unit = vm.unit
    display_unit = vm.display_unit
    precision = vm.display_precision

    display_unit = _UNIT_DISPLAY_ALIAS.get(display_unit, display_unit)

    if unit == "ratio" and display_unit == "%":
        value = value * 100
    if unit == "元" and display_unit == "万元":
        value = value / Decimal(10000)

    rounded = _round_half_up(value, precision)
    if precision <= 0:
        text = str(int(rounded))
    else:
        text = f"{rounded:.{precision}f}"
    return _group(text)


def format_numeric_plain(vm: ValueWithMeta) -> str:
    """只出数字（单位由表头承载），用于表格列内强对齐。"""
    return _format_plain(vm)


def format_numeric(vm: ValueWithMeta) -> str:
    """把 ValueWithMeta 渲染为最终展示文本。

    单位三铁律：
      1. unit=ratio, display_unit=% → ×100 后加 %
      2. unit=%, display_unit=% → 原样加 %
      3. 其它比率不预乘 100
    另：元 → 万元 除以 10000。
    """
    text = _format_plain(vm)
    display_unit = _UNIT_DISPLAY_ALIAS.get(vm.display_unit, vm.display_unit)

    if display_unit == "%":
        return text + "%"
    if display_unit:
        return f"{text} {display_unit}"
    return text


def format_decimal(value: Decimal, precision: int, suffix: str = "") -> str:
    """裸 Decimal → 展示文本（用于校验性复算的显示，不含治理字段）。"""
    rounded = _round_half_up(value, precision)
    if precision <= 0:
        text = str(int(rounded))
    else:
        text = f"{rounded:.{precision}f}"
    text = _group(text)
    return text + suffix if suffix else text
