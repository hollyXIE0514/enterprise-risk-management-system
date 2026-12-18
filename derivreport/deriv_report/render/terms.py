"""术语表：上游英文字段标识 → 报告应使用的中文专业名词。

报告正文只允许出现中文术语；英文字段名（snake_case / 希腊字母名 / IV、HV 缩写）
在 N5 一律阻断，避免"搬运字段"式表达。
"""

from __future__ import annotations

import re

FIELD_ZH: dict[str, str] = {
    # 市场
    "spot_price": "现货价",
    "futures_price": "期货价",
    "basis": "基差",
    "historical_volatility": "历史波动率",
    "implied_volatility": "隐含波动率",
    "price_series": "价格序列",
    "price_stats": "价格统计",
    "current_price": "期末价",
    "high_price": "区间最高价",
    "low_price": "区间最低价",
    "max_gain_pct": "最大涨幅",
    "max_drawdown_pct": "最大回撤",
    "amplitude": "振幅",
    # 合约与定价
    "strike_price": "看涨执行价",
    "put_strike": "看跌执行价",
    "expiration_date": "到期日",
    "tenor_years": "剩余期限（年）",
    "notional_quantity": "名义数量",
    "premium_per_unit": "单位权利金",
    "total_premium": "权利金总额",
    "premium_cost": "权利金成本",
    "max_loss": "最大损失",
    "breakeven_price": "盈亏平衡价",
    "breakeven": "盈亏平衡价",
    "coverage_ratio": "覆盖率",
    "uncovered_quantity": "未覆盖数量",
    "hedge_quantity": "对冲数量",
    "external_purchase_quantity": "外部采购量",
    "premium_to_notional_ratio": "权利金占名义本金比",
    "notional_principal": "名义本金",
    # 情景
    "terminal_price": "到期价",
    "price_change_pct": "价格变动幅度",
    "unhedged_cashflow": "未对冲现金流",
    "hedged_cashflow": "对冲后现金流",
    "option_payoff": "期权赔付",
    "cost_saving": "成本节约",
    "scenario_type": "情景类型",
    "scenario_status": "情景可计算状态",
    # 希腊字母
    "delta": "德尔塔",
    "gamma": "伽马",
    "vega": "维加",
    "theta": "西塔",
    "rho": "柔值",
    # 其他
    "risk_type": "风险类型",
    "exposure_direction": "敞口方向",
    "payoff_direction": "赔付方向",
    "hedge_horizon_months": "对冲期限（月）",
    "coverage_period_months": "覆盖期（月）",
}

# 英文缩写（报告中应写中文全称）
ABBR_ZH = {"IV": "隐含波动率", "HV": "历史波动率"}

_SNAKE = re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b")
_GREEK = re.compile(r"\b(delta|gamma|vega|theta|rho)\b", re.IGNORECASE)
_ABBR = re.compile(r"\b(IV|HV)\b")


def zh_name(field: str) -> str:
    return FIELD_ZH.get(field, field)


def find_english_tokens(text: str) -> list[str]:
    """返回正文中出现的英文标识（去重、保序）。"""
    hits: list[str] = []
    for m in _SNAKE.finditer(text or ""):
        hits.append(m.group(0))
    for m in _GREEK.finditer(text or ""):
        hits.append(m.group(0))
    for m in _ABBR.finditer(text or ""):
        hits.append(m.group(0))
    seen, out = set(), []
    for h in hits:
        if h.lower() not in seen:
            seen.add(h.lower())
            out.append(h)
    return out


def glossary() -> dict[str, str]:
    d = dict(FIELD_ZH)
    d.update(ABBR_ZH)
    return d
