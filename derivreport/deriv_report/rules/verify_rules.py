"""rules/verify_rules.py：核验层规则（V31-V41 + 数量校验）。

view=None（适配器早退，如版本协商失败）时跳过：入口层规则已拦截。
"""

from __future__ import annotations

from decimal import Decimal

from ..contracts.logical import DirectionCode, Severity
from .engine import RuleResult, register


def _no_view(ctx, rid):
    if ctx.get("view") is None:
        return RuleResult(rid, Severity.BLOCKING, True)
    return None


@register("V31_lock_split")
def v31_lock_split(ctx):
    if (r := _no_view(ctx, "V31_lock_split")) is not None:
        return r
    view = ctx["view"]
    for p in view.risk_paths:
        if p.locked_quantity is None or p.open_quantity is None:
            continue  # 缺锁价拆分：T3 过渡，缺失由 N0 记 GAP
        ext = p.external_purchase_quantity.value if p.external_purchase_quantity else None
        if ext is None:
            continue
        expected = ext * Decimal(p.coverage_period_months or 1)
        actual = p.locked_quantity.value + p.open_quantity.value
        if expected != 0 and abs(expected - actual) / expected > Decimal("1e-6"):
            return RuleResult(
                "V31_lock_split", Severity.BLOCKING, False,
                "锁价拆分不完备", p.path_id, expected, actual,
            )
    return RuleResult("V31_lock_split", Severity.BLOCKING, True)


@register("V32_hedge_not_exceed_exposure")
def v32_hedge_not_exceed_exposure(ctx):
    if (r := _no_view(ctx, "V32_hedge_not_exceed_exposure")) is not None:
        return r
    view = ctx["view"]
    for p in view.risk_paths:
        if p.hedge_quantity is None or p.external_purchase_quantity is None:
            continue
        period = Decimal(p.coverage_period_months or 1)
        limit = p.external_purchase_quantity.value * period
        if p.hedge_quantity.value > limit:
            return RuleResult(
                "V32_hedge_not_exceed_exposure", Severity.BLOCKING, False,
                "名义量越敞口量", p.path_id, limit, p.hedge_quantity.value,
            )
    return RuleResult("V32_hedge_not_exceed_exposure", Severity.BLOCKING, True)


@register("V34_scenario_computable")
def v34_scenario_computable(ctx):
    if (r := _no_view(ctx, "V34_scenario_computable")) is not None:
        return r
    view = ctx["view"]
    for sc in view.scenarios:
        if sc.scenario_status != "COMPUTABLE" and sc.numeric_fields:
            return RuleResult(
                "V34_scenario_computable", Severity.BLOCKING, False,
                "情景不可计算却给数值", sc.run_id, "COMPUTABLE", sc.scenario_status,
            )
    return RuleResult("V34_scenario_computable", Severity.BLOCKING, True)


@register("V37_direction_consistency")
def v37_direction_consistency(ctx):
    if (r := _no_view(ctx, "V37_direction_consistency")) is not None:
        return r
    view = ctx["view"]
    pd = view.contract_terms.payoff_direction
    if not pd:
        return RuleResult("V37_direction_consistency", Severity.BLOCKING, True)
    for p in view.risk_paths:
        expected = "PAY_ON_UP" if p.exposure_direction == DirectionCode.INPUT_COST else "PAY_ON_DOWN"
        if pd != expected:
            return RuleResult(
                "V37_direction_consistency", Severity.BLOCKING, False,
                "方向冲突", p.path_id, expected, pd,
            )
    return RuleResult("V37_direction_consistency", Severity.BLOCKING, True)


@register("V41_coverage_denominator")
def v41_coverage_denominator(ctx):
    if (r := _no_view(ctx, "V41_coverage_denominator")) is not None:
        return r
    view = ctx["view"]
    for p in view.risk_paths:
        if p.external_purchase_quantity is None:
            return RuleResult(
                "V41_coverage_denominator", Severity.BLOCKING, False,
                "覆盖率分母缺 external_purchase_quantity", p.path_id, "必填", None,
            )
    return RuleResult("V41_coverage_denominator", Severity.BLOCKING, True)


@register("V21_nominal_three_way")
def v21_nominal_three_way(ctx):
    if (r := _no_view(ctx, "V21_nominal_three_way")) is not None:
        return r
    view = ctx["view"]
    inst_notional = view.contract_terms.notional_quantity
    if inst_notional is None:
        return RuleResult("V21_nominal_three_way", Severity.BLOCKING, True)
    for p in view.risk_paths:
        if p.hedge_quantity is not None and p.hedge_quantity.value != inst_notional.value:
            return RuleResult(
                "V21_nominal_three_way", Severity.BLOCKING, False,
                "名义量三处不同值", p.path_id, inst_notional.value, p.hedge_quantity.value,
            )
    return RuleResult("V21_nominal_three_way", Severity.BLOCKING, True)


@register("QTY_minimum_counts")
def qty_minimum_counts(ctx):
    if (r := _no_view(ctx, "QTY_minimum_counts")) is not None:
        return r
    view = ctx["view"]
    checks = [
        ("facts>=8", len(view.company_facts) >= 8, len(view.company_facts)),
        ("risk_paths 1-3", 1 <= len(view.risk_paths) <= 3, len(view.risk_paths)),
        ("top_cases 3-5", 3 <= len(view.case_records) <= 5, len(view.case_records)),
        ("transferability==cases", len(view.transferability) == len(view.case_records), len(view.transferability)),
        ("scenarios>=3", len(view.scenarios) >= 3, len(view.scenarios)),
        ("price_series>=21", len(view.market_snapshot.price_series) >= 21, len(view.market_snapshot.price_series)),
    ]
    for name, ok, actual in checks:
        if not ok:
            return RuleResult(
                "QTY_minimum_counts", Severity.BLOCKING, False,
                f"数量校验失败: {name}", name, "达标", actual,
            )
    return RuleResult("QTY_minimum_counts", Severity.BLOCKING, True)
