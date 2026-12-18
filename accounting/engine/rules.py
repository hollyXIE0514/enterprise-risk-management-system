"""规则层：套期工具与被套期项目的合格性、有效性三条件、再平衡判定。

对应 CAS 24 第五至八条（工具）、第九至十三条（项目）、第十五至十八条（评估）。
所有规则返回 RuleResult，调用方按 severity 决定阻断还是提示。
"""

from __future__ import annotations

from decimal import Decimal

from .models import (
    Conclusion,
    Effectiveness,
    HedgeRelation,
    HedgeType,
    InstrumentKind,
    ItemKind,
    RiskType,
    RuleResult,
    Valuation,
    ratio,
)

# 指定数量与工具数量的允许偏差，超过说明档案与实际情况脱节
RATIO_TOLERANCE = Decimal("0.01")


def check_eligibility(relation: HedgeRelation) -> list[RuleResult]:
    rel = relation
    results: list[RuleResult] = []

    # R01 套期工具合格：衍生工具，或仅用于外汇风险套期的非衍生工具
    if rel.instrument.is_written_option:
        results.append(
            RuleResult("R01", "套期工具合格", False, "签出期权不得作为套期工具，只有购入期权可以", "fail")
        )
    elif not rel.instrument.is_derivative and rel.hedged.risk is not RiskType.FX:
        results.append(
            RuleResult("R01", "套期工具合格", False, "非衍生金融工具只能用于外汇风险套期", "fail")
        )
    else:
        kind = "非衍生工具（外汇风险）" if not rel.instrument.is_derivative else "衍生工具"
        results.append(RuleResult("R01", "套期工具合格", True, f"{kind}，以公允价值计量且其变动计入当期损益", "info"))

    # R02 被套期项目合格：预期交易必须极可能发生
    if rel.hedged.kind is ItemKind.FORECAST and not rel.hedged.is_probable:
        results.append(RuleResult("R02", "被套期项目合格", False, "预期交易未标注为极可能发生，不能指定", "fail"))
    else:
        results.append(
            RuleResult("R02", "被套期项目合格", True, f"{rel.hedged.kind.label}，金额可单独识别并可靠计量", "info")
        )

    # R03 指定时点：应在套期开始时或之前完成书面指定
    if rel.designated_on > rel.instrument.start:
        results.append(
            RuleResult(
                "R03",
                "指定时点",
                False,
                f"指定日 {rel.designated_on} 晚于工具起始日 {rel.instrument.start}，不得追溯指定",
                "fail",
            )
        )
    else:
        results.append(RuleResult("R03", "指定时点", True, f"指定日 {rel.designated_on}，不晚于工具起始日", "info"))

    # R04 书面文件
    results.append(
        RuleResult(
            "R04",
            "书面指定文件",
            rel.doc_complete,
            "备忘录已载明工具、项目、风险性质、评估方法与比率依据" if rel.doc_complete else "缺少书面指定文件或要素不全",
            "fail" if not rel.doc_complete else "info",
        )
    )

    # R05 档案比率与数量一致
    implied = ratio(rel.instrument.notional / rel.hedged.notional)
    if abs(implied - rel.ratio) > RATIO_TOLERANCE:
        results.append(
            RuleResult(
                "R05",
                "比率与名义金额一致",
                False,
                f"档案比率 {rel.ratio}，按名义金额计算应为 {implied}",
                "fail",
            )
        )
    else:
        results.append(RuleResult("R05", "比率与名义金额一致", True, f"比率 {rel.ratio} 与名义金额匹配", "info"))

    # R06 比率区间：内控监控线，不改变准则结论
    in_band = rel.rebalancing_floor <= rel.ratio <= rel.rebalancing_cap
    results.append(
        RuleResult(
            "R06",
            "套期比率区间",
            in_band,
            f"比率 {rel.ratio}，内控区间 {rel.rebalancing_floor}–{rel.rebalancing_cap}",
            "info" if in_band else "warn",
        )
    )

    # R07 经济关系证据
    results.append(
        RuleResult(
            "R07",
            "经济关系证据",
            rel.economic_relationship,
            "价格同源、方向相反，经济关系成立" if rel.economic_relationship else "未取得经济关系成立的证据",
            "fail" if not rel.economic_relationship else "info",
        )
    )

    return results


def is_eligible(results: list[RuleResult]) -> bool:
    return all(r.passed for r in results if r.severity == "fail")


def assess_effectiveness(relation: HedgeRelation, valuation: Valuation) -> Effectiveness:
    rel = relation
    fv = valuation.instrument_fv
    pv = valuation.hedged_pv

    # 拆分套期成本时，有效性按被指定的即期要素评估，而不是工具整体
    base = fv
    if relation.cost_of_hedging and valuation.spot_component is not None:
        base = valuation.spot_component

    abs_fv, abs_pv = abs(base), abs(pv)

    if abs_fv == 0 or abs_pv == 0:
        offset = Decimal("0.0000")
    else:
        offset = ratio(min(abs_fv, abs_pv) / max(abs_fv, abs_pv))

    opposite = base * pv < 0
    economic = rel.economic_relationship and (opposite or fv == 0 or pv == 0)
    credit_ok = not rel.credit_dominant
    ratio_ok = rel.rebalancing_floor <= rel.ratio <= rel.rebalancing_cap

    notes: list[str] = []
    if not opposite and base != 0 and pv != 0:
        notes.append("工具与项目同向变动，未形成抵销，经济关系不成立")
    if rel.credit_dominant:
        notes.append("信用风险影响占主导，不再满足有效性要求")
    if not rel.objective_unchanged:
        notes.append("风险管理目标已变化")

    if not economic or not credit_ok or not rel.objective_unchanged:
        conclusion = Conclusion.TERMINATE
    elif not ratio_ok:
        conclusion = Conclusion.REBALANCE
        notes.append(f"比率 {rel.ratio} 超出 {rel.rebalancing_floor}–{rel.rebalancing_cap}，应先评估再平衡")
    else:
        conclusion = Conclusion.EFFECTIVE

    return Effectiveness(
        economic=economic,
        credit_ok=credit_ok,
        ratio_ok=ratio_ok,
        offset=offset,
        conclusion=conclusion,
        notes=tuple(notes),
    )
