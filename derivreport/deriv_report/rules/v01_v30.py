"""rules/v01_v30.py：跨字段一致性规则（数据清单 v3.0 §6.2，V01–V30）。

按数据清单 §6.2 逐条实现可确定校验的项；需额外字段（如 scenario_type、
expiration_date、legs.premium）的项以 pass 占位并标注待补字段。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from ..contracts.logical import Severity
from .engine import RuleResult, register


def _no_view(ctx, rid):
    if ctx.get("view") is None:
        return RuleResult(rid, Severity.BLOCKING, True)
    return None


@register("V02_refs_resolvable")
def v02(ctx):
    if (r := _no_view(ctx, "V02_refs_resolvable")) is not None:
        return r
    view = ctx["view"]
    evidence_ids = {e.ref_id for e in view.evidence_index.company_refs + view.evidence_index.context_refs}
    for p in view.risk_paths:
        for f in p.factors:
            if f.evidence_ref and f.evidence_ref not in evidence_ids:
                return RuleResult("V02_refs_resolvable", Severity.BLOCKING, False, "引用不可解析", p.path_id, f.evidence_ref)
    return RuleResult("V02_refs_resolvable", Severity.BLOCKING, True)


@register("V05_coverage_basis")
def v05(ctx):
    if (r := _no_view(ctx, "V05_coverage_basis")) is not None:
        return r
    view = ctx["view"]
    notional = view.contract_terms.notional_quantity
    if notional is None or notional.value == 0:
        return RuleResult("V05_coverage_basis", Severity.BLOCKING, True)
    for p in view.risk_paths:
        ext = p.external_purchase_quantity
        if ext is None or ext.value == 0:
            continue
        expected = notional.value / ext.value
        cov = view.coverage_check.coverage_ratio
        if cov is not None and abs(expected - cov.value) > Decimal("0.01"):
            return RuleResult("V05_coverage_basis", Severity.BLOCKING, False, "覆盖率基数不符", p.path_id, expected, cov.value)
    return RuleResult("V05_coverage_basis", Severity.BLOCKING, True)


@register("V06_scenario_cashflow")
def v06(ctx):
    if (r := _no_view(ctx, "V06_scenario_cashflow")) is not None:
        return r
    view = ctx["view"]
    for sc in view.scenarios:
        nf = sc.numeric_fields
        if "futures_payoff" in nf:
            required = {"terminal_price", "unhedged_cashflow", "hedged_cashflow", "cost_saving"}
            terms = view.pricing_result.numeric_fields
            if not required.issubset(nf) or not {"entry_mark", "notional_quantity", "eligible"}.issubset(terms):
                return RuleResult("V06_scenario_cashflow", Severity.BLOCKING, False, "期货情景字段不全", sc.run_id)
            price = nf["terminal_price"].value
            payoff = (price - terms["entry_mark"].value) * terms["notional_quantity"].value
            before = terms["eligible"].value * price
            if (nf["futures_payoff"].value != payoff or nf["cost_saving"].value != payoff
                    or nf["unhedged_cashflow"].value != before or nf["hedged_cashflow"].value != before-payoff):
                return RuleResult("V06_scenario_cashflow", Severity.BLOCKING, False, "期货采购现金流勾稽不符", sc.run_id)
            continue
        if not all(k in nf for k in ("unhedged_cashflow", "premium_cost", "option_payoff", "hedged_cashflow")):
            continue
        expected = nf["unhedged_cashflow"].value + nf["premium_cost"].value - nf["option_payoff"].value
        actual = nf["hedged_cashflow"].value
        if abs(expected - actual) > Decimal("0.01"):
            return RuleResult("V06_scenario_cashflow", Severity.BLOCKING, False, "情景现金流勾稽不符", sc.run_id, expected, actual)
    return RuleResult("V06_scenario_cashflow", Severity.BLOCKING, True)


@register("V09_shock_sign")
def v09(ctx):
    if (r := _no_view(ctx, "V09_shock_sign")) is not None:
        return r
    view = ctx["view"]
    for c in view.case_records:
        if c.shock_direction == "UP" and c.shock_magnitude is not None and c.shock_magnitude.value < 0:
            return RuleResult("V09_shock_sign", Severity.BLOCKING, False, "UP 冲击幅度不能为负", c.case_id)
    return RuleResult("V09_shock_sign", Severity.BLOCKING, True)


@register("V13_premium_consistency")
def v13(ctx):
    if (r := _no_view(ctx, "V13_premium_consistency")) is not None:
        return r
    nf = ctx["view"].pricing_result.numeric_fields
    if "premium_total" in nf and "price" in nf and "notional_quantity" in nf:
        expected = nf["price"].value * nf["notional_quantity"].value
        actual = nf["premium_total"].value
        tol = max(Decimal("0.01"), abs(expected) * Decimal("1e-6"))
        if abs(expected - actual) > tol:
            return RuleResult("V13_premium_consistency", Severity.BLOCKING, False, "保费勾稽不符", "premium_total", expected, actual)
    return RuleResult("V13_premium_consistency", Severity.BLOCKING, True)


@register("V16_price_series")
def v16(ctx):
    if (r := _no_view(ctx, "V16_price_series")) is not None:
        return r
    series = ctx["view"].market_snapshot.price_series
    if len(series) < 21:
        return RuleResult("V16_price_series", Severity.BLOCKING, False, "价格序列 <21 点", "price_series", 21, len(series))
    dates = [p.as_of for p in series]
    if dates != sorted(set(dates)):
        return RuleResult("V16_price_series", Severity.BLOCKING, False, "价格序列非升序/有重复", "price_series")
    return RuleResult("V16_price_series", Severity.BLOCKING, True)


@register("V19_gamma_precision")
def v19(ctx):
    if (r := _no_view(ctx, "V19_gamma_precision")) is not None:
        return r
    nf = ctx["view"].pricing_result.numeric_fields
    if "gamma" in nf and nf["gamma"].display_precision < 6:
        return RuleResult("V19_gamma_precision", Severity.BLOCKING, False, "gamma 精度 <6", "gamma")
    return RuleResult("V19_gamma_precision", Severity.BLOCKING, True)


@register("V22_cost_qualitative")
def v22(ctx):
    if (r := _no_view(ctx, "V22_cost_qualitative")) is not None:
        return r
    view = ctx["view"]
    total = view.pricing_result.numeric_fields.get("premium_total")
    if total is not None and total.value != 0:
        narrative = view.design_rationale.narrative or ""
        if "零成本" in narrative or "无成本" in narrative:
            return RuleResult("V22_cost_qualitative", Severity.BLOCKING, False, "成本定性矛盾（净支出非零）", "design_rationale")
    return RuleResult("V22_cost_qualitative", Severity.BLOCKING, True)


@register("V25_price_stats")
def v25(ctx):
    if (r := _no_view(ctx, "V25_price_stats")) is not None:
        return r
    stats = ctx["view"].market_snapshot.price_stats
    if "high_price" not in stats or "low_price" not in stats:
        return RuleResult("V25_price_stats", Severity.BLOCKING, True)
    high = stats["high_price"].value
    low = stats["low_price"].value
    if low == 0:
        return RuleResult("V25_price_stats", Severity.BLOCKING, True)
    if "max_gain_pct" in stats:
        expected = (high - low) / low * 100
        actual = stats["max_gain_pct"].value
        if abs(expected - actual) > Decimal("1"):
            return RuleResult("V25_price_stats", Severity.BLOCKING, False, "max_gain 自洽不符", "max_gain_pct", expected, actual)
    return RuleResult("V25_price_stats", Severity.BLOCKING, True)


_VALID_UNITS = {
    "元/吨", "元", "万元", "吨", "吨/月", "吨/年", "手", "倍", "年", "月", "日",
    "ratio", "%", "无量纲", "1/(元/吨)", "元/吨/日", "元/吨 per 1%",
}


@register("V03_tenor")
def v03(ctx):
    if (r := _no_view(ctx, "V03_tenor")) is not None:
        return r
    view = ctx["view"]
    ct = view.contract_terms
    if ct.tenor_years is None or ct.expiration_date is None:
        return RuleResult("V03_tenor", Severity.BLOCKING, True)
    try:
        exp = date.fromisoformat(ct.expiration_date)
    except ValueError:
        return RuleResult("V03_tenor", Severity.BLOCKING, True)
    expected = Decimal((exp - view.market_snapshot.as_of).days) / Decimal(365)
    actual = ct.tenor_years.value
    if abs(expected - actual) > Decimal("0.005"):
        return RuleResult("V03_tenor", Severity.BLOCKING, False, "期限勾稽不符", "tenor", expected, actual)
    return RuleResult("V03_tenor", Severity.BLOCKING, True)


@register("V07_scenario_types")
def v07(ctx):
    if (r := _no_view(ctx, "V07_scenario_types")) is not None:
        return r
    types = {s.scenario_type for s in ctx["view"].scenarios if s.scenario_type}
    required = {"OPTIMISTIC", "NEUTRAL", "PESSIMISTIC"}
    if not required.issubset(types):
        return RuleResult("V07_scenario_types", Severity.BLOCKING, False, "情景类型不齐备", "scenario_type", required, types)
    return RuleResult("V07_scenario_types", Severity.BLOCKING, True)


@register("V10_case_risk_types")
def v10(ctx):
    if (r := _no_view(ctx, "V10_case_risk_types")) is not None:
        return r
    for c in ctx["view"].case_records:
        if c.risk_type and c.applicable_risk_types and c.risk_type not in c.applicable_risk_types:
            return RuleResult("V10_case_risk_types", Severity.BLOCKING, False, "案例风险类型不包含", c.case_id, c.risk_type, c.applicable_risk_types)
    return RuleResult("V10_case_risk_types", Severity.BLOCKING, True)


@register("V18_unit_enum")
def v18(ctx):
    if (r := _no_view(ctx, "V18_unit_enum")) is not None:
        return r
    view = ctx["view"]
    for k, vm in view.pricing_result.numeric_fields.items():
        if vm.unit not in _VALID_UNITS or vm.display_unit not in _VALID_UNITS:
            return RuleResult("V18_unit_enum", Severity.BLOCKING, False, "单位不在枚举内", k, vm.unit, vm.display_unit)
    for f in view.company_facts:
        if f.value.unit not in _VALID_UNITS or f.value.display_unit not in _VALID_UNITS:
            return RuleResult("V18_unit_enum", Severity.BLOCKING, False, "单位不在枚举内", f.field, f.value.unit, f.value.display_unit)
    return RuleResult("V18_unit_enum", Severity.BLOCKING, True)


@register("V20_no_prerounding")
def v20(ctx):
    if (r := _no_view(ctx, "V20_no_prerounding")) is not None:
        return r
    for k, vm in ctx["view"].pricing_result.numeric_fields.items():
        exp = vm.value.as_tuple().exponent
        decimals = max(0, -exp) if isinstance(exp, int) else 0
        if decimals < vm.display_precision:
            return RuleResult("V20_no_prerounding", Severity.BLOCKING, False, "预舍入", k, vm.value, vm.display_precision)
    return RuleResult("V20_no_prerounding", Severity.BLOCKING, True)


@register("V23_legs_premium")
def v23(ctx):
    if (r := _no_view(ctx, "V23_legs_premium")) is not None:
        return r
    view = ctx["view"]
    legs = [l for l in view.contract_terms.legs if l.premium_per_unit is not None]
    if len(legs) < 2:
        return RuleResult("V23_legs_premium", Severity.BLOCKING, True)
    total = sum((l.premium_per_unit.value if l.side == "BUY" else -l.premium_per_unit.value) for l in legs)
    net = view.pricing_result.numeric_fields.get("price")
    if net is not None and abs(total - net.value) > Decimal("0.005"):
        return RuleResult("V23_legs_premium", Severity.BLOCKING, False, "分腿勾稽不符", "net_premium", total, net.value)
    return RuleResult("V23_legs_premium", Severity.BLOCKING, True)
