"""精炼版（report-template-lite.md v0.2）确定性主张。

八章结构：结论先行 → 风险画像与矛盾定位 → 工具与基准数据 →
对冲模式再比较 → 方案结构与成本优化 → 报价明细 →
全价格区间情景模拟 → 备选方案对比。

纪律与详细版一致：
- 数值一律走五命名空间占位符（本模块只用 mr 命名空间）；
- 不在正文写具体数值、日期、英文缩写；
- 所有主张绑定 anchor_refs；
- 免责声明整段引用固定模板，不允许模型改写。
"""

from __future__ import annotations

import re
from typing import Any

from ..contracts.logical import DirectionCode, LogicalView
from ..lite_metrics import LITE_RUN_ID, _is_multi, build_lite_numeric
from ..report_spec import LITE_CHAPTER_TITLES

_TYPE_MULTI = "SYNTHETIC_MULTIBATCH"
_DIRECTION_LABEL = {
    DirectionCode.INPUT_COST: "采购成本上行",
    DirectionCode.OUTPUT_REVENUE: "销售回款下行",
}
_PH = re.compile(r"\{\{mr:([^}]+)\}\}")

DISCLAIMER_TEXT = (
    "本报告结论止于方案评估，不构成任何投资或交易建议，也不构成买入、卖出或持有的交易指令；"
    "是否实施、规模与时点由企业自行决策。全部测算基于仿真假设，无概率含义，不保证未来表现。"
)


def _ph(field: str) -> str:
    return "{{mr:" + LITE_RUN_ID + "." + field + "}}"


def _info(view: LogicalView) -> dict[str, Any]:
    from ..lite_decision import (
        disclosure_risk_flags,
        extract_pricing_disclosure,
        extract_recommendation,
        normalize_dynamic_windows,
        select_alternative,
    )
    from ..lite_facts import build_plan_facts
    from ..render.labels import company_short

    nf = view.pricing_result.numeric_fields
    params = view.pricing_result.parameters or {}
    multi = _is_multi(view)
    facts = build_plan_facts(view)
    lift = build_lite_numeric(view)
    if not lift:
        raise ValueError("精炼版指标层未生成（LITE-001 缺失）")
    direction = facts.direction
    company = company_short(view) or view.company_profile.company_name
    structure = facts.structure
    alt: dict[str, Any] = {}
    futures: dict[str, Any] = {}
    base: dict[str, Any] = {}
    focus_parts: list[dict] = []
    rows: list[dict] = []
    rows_by_id: dict[str, dict] = {}
    rec = extract_recommendation(params)
    primary_id = ""
    alt_spec_id = ""
    selection_kind = "single"
    alt_source = ""
    alt_compare: dict[str, Any] = {}
    focus_id = str(params.get("focus") or "") if multi else ""
    period_key_by_date = {str(p.date): key for key, p in facts.periods.items()}

    def _period_keys(row: dict) -> list[str]:
        keys: list[str] = []
        for part in row.get("parts") or []:
            raw = str(part.get("period") or "")
            key = period_key_by_date.get(raw, raw)
            if key and key not in keys:
                keys.append(key)
        return keys

    def _period_label(key: str) -> str:
        period = facts.periods.get(key)
        return period.label if period is not None else key

    def _metric(prefix: str, suffix: str):
        vm = nf.get(prefix + suffix)
        return vm.value if vm is not None else None

    if multi:
        rows = params.get("rows") or []
        rows_by_id = {str(r.get("id")): r for r in rows}
        focus = rows_by_id.get(focus_id) or next(r for r in rows if r["id"] == params["focus"])
        focus_parts = focus.get("parts") or []
        others = [r for r in rows if r["id"] not in (params["focus"], "BASELINE")]
        base = next(r for r in rows if r["id"] == "BASELINE")
        futures = next((r for r in others if "期货" in str(r.get("label", ""))), {})
        def _match_row_id(candidate: str) -> str:
            if candidate in rows_by_id:
                return candidate
            for row in rows:
                if candidate and str(row.get("label") or "") == candidate:
                    return str(row.get("id"))
            return ""

        primary_id = _match_row_id(rec["primary_id"])
        alt_spec_id = _match_row_id(rec["alternative_id"])
        alt_row, alt_source = select_alternative(params, nf, focus_id, rows)
        alt = ({**alt_row, "prefix": alt_row.get("prefix", ""),
                "label": alt_row.get("label") or alt_row.get("id") or "备选方案"}
               if alt_row else {})
        futures = {**futures, "prefix": futures.get("prefix", "")} if futures else {}

        if facts.is_compare_only:
            selection_kind = "compare"
        elif facts.is_baseline:
            selection_kind = "baseline"
        elif primary_id and focus_id == primary_id:
            selection_kind = "model_primary"
        elif alt_spec_id and focus_id == alt_spec_id:
            selection_kind = "model_alternative"
        elif primary_id and focus_id != primary_id:
            selection_kind = "manual"
        else:
            selection_kind = "selected"

        if alt and alt.get("prefix"):
            alt_pre = alt["prefix"]
            fw, fp, fk = (_metric(str(focus.get("prefix") or ""), s) for s in ("worst", "premium", "peak"))
            aw, ap, ak = (_metric(alt_pre, s) for s in ("worst", "premium", "peak"))
            f_keys, a_keys = _period_keys(focus), _period_keys(alt)
            if all(v is not None for v in (fw, fp, fk, aw, ap, ak)):
                def _high(f, a):
                    return "focus" if f > a else "alt" if a > f else "tie"

                def _low(f, a):
                    return "focus" if f < a else "alt" if a < f else "tie"

                if f_keys == a_keys:
                    cov = "tie"
                elif len(f_keys) > len(a_keys):
                    cov = "focus"
                elif len(a_keys) > len(f_keys):
                    cov = "alt"
                else:
                    cov = "different"
                alt_compare = {
                    "worst": _high(fw, aw),
                    "premium": _low(fp, ap),
                    "peak": _low(fk, ak),
                    "coverage": cov,
                    "focus_periods": f_keys,
                    "alt_periods": a_keys,
                    "focus_period_text": "、".join(_period_label(k) for k in f_keys) or "未覆盖期间",
                    "alt_period_text": "、".join(_period_label(k) for k in a_keys) or "未覆盖期间",
                }

    stronger_count = 0
    if "stronger_candidates" in lift:
        stronger_count = int(lift["stronger_candidates"].value)
    dominated = bool(rec.get("dominated")) or stronger_count > 0
    disclosure, pricing_check = extract_pricing_disclosure(params)
    windows = normalize_dynamic_windows(params)
    risk_flags = disclosure_risk_flags(disclosure, pricing_check, windows)
    primary_label = ""
    if primary_id and primary_id in rows_by_id:
        primary_label = str(rows_by_id[primary_id].get("label") or primary_id)
    display_subject = facts.subject
    if selection_kind == "manual":
        display_subject = "人工指定方案"
    elif selection_kind == "model_alternative":
        display_subject = "模型备选方案"
    return {
        "nf": nf,
        "params": params,
        "multi": multi,
        "direction": direction,
        "company": company,
        "underlying": facts.underlying,
        "structure": structure,
        "alt": alt,
        "alt_id": alt.get("id", ""),
        "alt_source": alt_source,
        "alt_compare": alt_compare,
        "futures": futures,
        "base": base,
        "focus_parts": focus_parts,
        "facts": facts,
        "is_baseline": facts.is_baseline,
        "is_compare_only": facts.is_compare_only,
        "futures_only": facts.is_futures_only,
        "has_sell_leg": facts.has_sell_leg,
        "has_barrier": facts.has_barrier,
        "has_collar": facts.has_collar,
        "legs_count": facts.option_count,
        "lift": lift,
        "subject": display_subject,
        "alt_label": alt.get("label", "备选方案") if multi else "不新增套保",
        "selection_kind": selection_kind,
        # 主导性标记与更优候选数量来自模型首选的交接记录：归属只按真实编号判定，
        # 人工改选（含改选基准）时不得把该结论套到当前展示方案上。
        "is_model_primary": bool(primary_id and focus_id == primary_id),
        "primary_id": primary_id,
        "primary_label": primary_label,
        "dominated": dominated,
        "stronger_count": stronger_count,
        "recommendation": rec,
        "pricing_disclosure": disclosure,
        "pricing_check": pricing_check,
        "dynamic_windows": windows,
        "risk_flags": risk_flags,
    }


def _claim(section: str, text: str, *, role: str = "body",
           claim_type: str = "MODEL_RESULT", criticality: str = "BLOCKING") -> dict:
    refs = [m.group(1) for m in _PH.finditer(text)]
    return {
        "section_id": section[:3],
        "section": section,
        "claim_text": text,
        "anchor_refs": refs,
        "claim_type": claim_type,
        "criticality": criticality,
        "role": role,
    }


def _has(x: dict, field: str) -> bool:
    return field in (x.get("lift") or {})


def _coverage_sentence(x: dict) -> str:
    facts = x["facts"]
    if facts.is_baseline:
        return "本方案为不新增套保（基准），不新增合约腿与覆盖数量。"
    if facts.parts:
        bits = [f"{part.period_label}按{_ph(part.period_key + '_covered')}安排{part.name}"
                for part in facts.parts if _has(x, part.period_key + "_covered")]
        if bits:
            return "方案中" + "，".join(bits) + "。"
    if _has(x, "covered_quantity"):
        return f"名义覆盖数量为{_ph('covered_quantity')}。"
    return ""


def _leg_role(leg, *, with_price: bool = False, x: dict | None = None) -> str:
    roles = {
        "BUY_CALL": "买入看涨，为采购成本提供上行保护",
        "BUY_PUT": "买入看跌，为销售回款提供下行保护",
        "SELL_CALL": "卖出看涨，收取权利金并在价格上涨时承担相应销售端义务",
        "SELL_PUT": "卖出看跌，收取权利金并在价格下跌时承担相应采购义务",
        "FUTURE": "期货腿按开仓价线性锁定价格，不支付期权权利金",
    }
    role = roles.get(leg.role_key, "合约腿")
    bits = [f"{leg.period_label}（{leg.product}）", role]
    extra = []
    if leg.barrier:
        extra.append("含障碍条款，按观察条件判断是否触发")
    if "亚式" in (leg.product + leg.name) or "均价" in (leg.product + leg.name):
        extra.append("按观察期均价结算")
    if "美式" in (leg.product + leg.name) or str(leg.exercise_style).upper() == "AMERICAN":
        extra.append("含美式行权条款")
    if extra:
        bits[-1] = bits[-1] + "，" + "，".join(extra)
    if with_price and x is not None and leg.is_option:
        prices = []
        if _has(x, f"leg_{leg.index}_strike"):
            prices.append(f"执行价{_ph(f'leg_{leg.index}_strike')}")
        if _has(x, f"leg_{leg.index}_premium"):
            prices.append(f"单位权利金{_ph(f'leg_{leg.index}_premium')}")
        if prices:
            bits.append("，".join(prices))
    return "，".join(bits)


def _legs_sentence(x: dict, *, with_price: bool = False) -> str:
    facts = x["facts"]
    if not facts.legs:
        return "不新增合约腿"
    return "；".join(_leg_role(leg, with_price=with_price, x=x) for leg in facts.legs)


def _flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() not in {"", "0", "false", "none", "null", "no"}


def _protection_scope(x: dict) -> dict[str, bool]:
    """按方向判断结构是否真正提供采购成本上限或销售回款下限。"""
    facts = x["facts"]
    input_cost = x["direction"] == DirectionCode.INPUT_COST
    if facts.is_futures_only:
        return {"input_cost": input_cost, "has_cap": True, "has_floor": True}
    if input_cost:
        return {"input_cost": True, "has_cap": facts.has_buy_call, "has_floor": False}
    return {"input_cost": False, "has_cap": False, "has_floor": facts.has_buy_put}


def _limit_bits(x: dict) -> list[str]:
    bits: list[str] = []
    if _has(x, "premium_budget"):
        bits.append(f"权利金上限{_ph('premium_budget')}")
    if _has(x, "liquidity_budget"):
        bits.append(f"资金上限{_ph('liquidity_budget')}")
    if _has(x, "max_coverage"):
        bits.append(f"覆盖比例上限{_ph('max_coverage')}")
    return bits


def _selection_sentence(x: dict, *, with_label: bool = False) -> str:
    kind = x.get("selection_kind")
    primary = (x.get("primary_label") or "") if with_label else ""
    if kind == "compare" and x.get("primary_label"):
        ref = primary or "模型首选方案"
        return f"本轮仅作方案比较，尚未指定主推方案；{ref}作为参照，当前以参考方案展示。"
    if kind == "model_primary":
        return "当前展示方案为模型首选。"
    if kind == "model_alternative":
        return (f"当前展示方案为模型备选，模型首选为{primary}。" if primary
                else "当前展示方案为模型备选。")
    if kind == "manual":
        if primary:
            return (
                f"当前展示为人工指定方案，模型首选为{primary}；"
                "以下模型风险提示归属模型首选，不因人工改选而转移。"
            )
        return "当前展示为人工指定方案，模型风险提示归属模型首选，不因人工改选而转移。"
    return ""


def _domination_sentence(x: dict) -> str:
    if not x.get("dominated"):
        return ""
    if x.get("is_model_primary"):
        owner, ref = x["subject"], "当前方案"
    else:
        owner, ref = "模型首选方案", "模型首选"
    if x.get("stronger_count", 0) > 0 and _has(x, "stronger_candidates"):
        return (
            f"复核提示：{owner}的记录显示另有{_ph('stronger_candidates')}可行方案在最差经营贡献、"
            f"权利金与资金峰值上均不劣于{ref}且至少一项更优，需核对期限、覆盖与合约条款能否解释取舍，"
            f"不能据此认定{ref}更优。"
        )
    return (
        f"复核提示：{owner}带有主导性标记，可能存在各项指标均不劣于{ref}的可行方案，"
        "具体数量以详细版测算记录为准，需核对期限、覆盖与合约条款能否解释取舍，"
        f"不能据此认定{ref}更优。"
    )


def _pricing_disclosure_sentence(x: dict) -> str:
    disc = x.get("pricing_disclosure") or {}
    check = x.get("pricing_check") or {}
    flags = x.get("risk_flags") or {}
    if not disc and not check and not flags.get("grid_issue") and not flags.get("direction_reversal"):
        return ""
    bits: list[str] = []
    if check:
        if _flag(check.get("switched")):
            bits.append("换模对照中至少一组改变了管理视角首选，部分候选的预算资格随之变化，临近限额的方案需复核")
        if _flag(check.get("partial")):
            bits.append("部分换模对照未完成复核，相关报价沿用原定价")
        if _flag(check.get("affected")) and _has(x, "pricing_delta"):
            bits.append(f"展示方案理论净值变化为{_ph('pricing_delta')}")
        if "feasible" in check and not _flag(check.get("feasible")):
            bits.append("换模后展示方案不再满足预算资格，需复核预算约束")
        if _has(x, "pricing_groups") and _has(x, "pricing_switch"):
            bits.append(f"换模对照覆盖{_ph('pricing_groups')}，其中{_ph('pricing_switch')}改变首选")
        if _flag(check.get("barrier_integral")) and (
            _has(x, "pricing_integral_added") or _has(x, "pricing_integral_removed")
        ):
            integral_bits = []
            if _has(x, "pricing_integral_added"):
                integral_bits.append(f"新增{_ph('pricing_integral_added')}个")
            if _has(x, "pricing_integral_removed"):
                integral_bits.append(f"退出{_ph('pricing_integral_removed')}个")
            bits.append("路径依赖条款改用离散积分复核后，可行候选" + "、".join(integral_bits))
    if disc and not bits:
        groups = disc.get("groups")
        if isinstance(groups, list) and groups and _has(x, "pricing_groups") and _has(x, "pricing_switch"):
            bits.append(f"换模对照覆盖{_ph('pricing_groups')}，其中{_ph('pricing_switch')}改变首选，部分候选的预算资格需复核")
        if str(disc.get("market_status") or "").upper() in ("NO_INDEPENDENT_QUOTES", "NO_QUOTES") or _flag(disc.get("no_independent_quotes")):
            bits.append("缺少同期独立报价，模型差异不能替代独立询价")
    if disc:
        contracts = disc.get("contracts")
        if isinstance(contracts, list):
            for item in contracts:
                if not isinstance(item, dict):
                    continue
                prefix = str(item.get("prefix") or "")
                rel_field = prefix + "relative"
                if prefix and _has(x, rel_field) and abs(float(x["lift"][rel_field].value)) >= 0.05:
                    bits.append(f"部分合约跨模型净价差异为{_ph(rel_field)}，价格可信度需复核")
                    break
            if any(isinstance(item, dict) and (item.get("excluded") or item.get("sampling_noise"))
                   for item in contracts) and not any("价格可信度" in bit for bit in bits):
                bits.append("部分合约存在模型剔除或抽样噪声，价格可信度需复核")
    if flags.get("grid_issue") or flags.get("direction_reversal"):
        risk_bits = []
        if flags.get("grid_issue"):
            risk_bits.append("部分情景格点精度不足")
        if flags.get("direction_reversal"):
            risk_bits.append("存在方向反转风险")
        bits.append("，".join(risk_bits) + "，需按合约条款与订单数量核对近端风险")
    if not bits:
        return ""
    return "定价复核提示：" + "；".join(bits) + "。"


def _dynamic_disclosure_sentences(x: dict) -> list[str]:
    windows = x.get("dynamic_windows") or []
    if not windows:
        return []
    facts = x["facts"]
    out: list[str] = []
    for window in windows:
        key = window["key"]
        period = facts.periods.get(key)
        label = window.get("label") or (period.label if period is not None else
                                        "近端" if key == "near" else "远端" if key == "far" else key)
        bits: list[str] = []
        if window.get("current") is not None and _has(x, f"{key}_current_sensitivity"):
            bits.append(f"当前净敏感量为{_ph(f'{key}_current_sensitivity')}")
        if window.get("future") is not None and _has(x, f"{key}_future_exposure"):
            bits.append(
                f"在价格与隐含波动率不变、未提前行权且首次观察完成的假设下，"
                f"未来剩余敞口变为{_ph(f'{key}_future_exposure')}"
            )
        if window.get("priority"):
            bits.append("模型将本窗口列为优先复核窗口")
        if window.get("independent_quote"):
            bits.append("建议独立询价")
        if window.get("grid_issue"):
            bits.append("部分情景格点精度不足")
        if window.get("direction_reversal"):
            bits.append("存在方向反转风险")
        if not bits:
            continue
        action = ("按合约条款和订单数量核对近端风险" if key == "near" else
                  "按定价进度复核远端保护" if key == "far" else "按对应期间复核保护进度")
        out.append(f"{label}动态敞口复核：" + "，".join(bits) + f"；需{action}。")
    if out and _has(x, "covered_quantity"):
        out.append(f"名义覆盖量为{_ph('covered_quantity')}，与当前净敏感量及未来剩余敞口口径不同，需分别核对。")
    return out


def _winner_phrase(label: str, code: str) -> str:
    if code == "tie":
        return f"{label}持平"
    if code == "different":
        return f"{label}覆盖窗口不同"
    return f"{label}以{'当前方案' if code == 'focus' else '对照方案'}占优"


def _compare_role(x: dict) -> str:
    if x.get("selection_kind") in ("manual", "model_alternative") or x.get("alt_source") == "模型首选":
        return "对照方案"
    return "备选方案"


def _s01(x: dict) -> list[dict]:
    u, s = x["underlying"], x["structure"]
    facts = x["facts"]
    subject = x["subject"]
    input_cost = x["direction"] == DirectionCode.INPUT_COST
    band_name = "有效成本带" if input_cost else "有效回款带"
    cost_word = "成本" if input_cost else "回款"
    coverage = _coverage_sentence(x)
    if facts.is_baseline:
        lead = f"本章说明比较基准：{s}不新增套保，作为评估其他结构的参照，关键指标与后文同源。"
        advice = (
            f"比较基准：以{s}作为不新增套保的参照，不支付期权权利金，也不新增合约义务；"
            f"按月采购敞口{_ph('monthly_exposure')}核算，覆盖率为{_ph('hedge_ratio')}。"
            "该基准保留全部价格波动，效果需与后文其他结构对照理解。"
        )
    elif facts.is_compare_only:
        lead = (
            f"本章说明比较口径：本轮仅作方案比较，尚未指定主推方案；以下以参考方案{s}展示，"
            f"关键指标与报价口径与后文同源。"
        )
        advice = (
            f"参考展示：以参考方案{s}呈现{u}价格风险的管理边界。按月采购敞口{_ph('monthly_exposure')}计算，"
            f"净权利金为{_ph('net_premium')}，月度管理成本为{_ph('monthly_management_cost')}，"
            f"{band_name}为{_ph('effective_cost_lower')}至{_ph('effective_cost_upper')}。{coverage}"
            "该参考方案仅用于比较，是否采用留待企业决策。"
        )
    else:
        lead = (
            f"本章回答方案是什么、为什么选它：{subject}为{s}，以可控的月度管理成本换取{band_name}"
            f"{_ph('effective_cost_lower')}至{_ph('effective_cost_upper')}，关键指标与报价口径与后文同源。"
        )
        scope = _protection_scope(x)
        if facts.is_futures_only:
            shape = "该结构按期货开仓价线性锁定价格，代价是放弃价格向有利方向运行时的全部收益。"
        elif facts.has_collar:
            shape = "该结构在有效边界内管理价格风险，同时保留部分有利方向收益。"
        elif facts.has_option_legs and input_cost and not scope["has_cap"] and facts.has_buy_put:
            shape = "该结构以支付权利金换取销售回款下行保护，不提供采购成本上限，同时保留部分有利方向收益。"
        elif facts.has_option_legs and (not input_cost) and not scope["has_floor"] and facts.has_buy_call:
            shape = "该结构以支付权利金换取采购成本上行保护，不提供销售回款下限，同时保留部分有利方向收益。"
        elif facts.has_option_legs:
            shape = "该结构以支付权利金换取边界保护，同时保留部分有利方向收益。"
        else:
            shape = "该结构按所列合约管理价格风险。"
        advice = (
            f"核心建议：以{s}管理{u}价格风险。按月采购敞口{_ph('monthly_exposure')}计算，"
            f"净权利金为{_ph('net_premium')}，月度管理成本为{_ph('monthly_management_cost')}，"
            f"{band_name}为{_ph('effective_cost_lower')}至{_ph('effective_cost_upper')}。{coverage}{shape}"
        )

    if facts.is_baseline:
        first = "第一，无新增权利金与义务：不新增套保不支付期权权利金，也不承担新合约义务，但价格向不利方向运行的风险完整保留。"
        second = "第二，保留全部波动：不新增套保完整保留价格向有利或不利方向变动的结果，也不产生新增保证金与追保安排。"
        third = "第三，成本结构简单：不新增套保不产生权利金与新增管理费用，但未锁定价格边界，需在预算中保留价格波动空间。"
    else:
        scope = _protection_scope(x)
        if input_cost and not scope["has_cap"]:
            if facts.has_buy_put:
                first = (
                    "第一，保护方向需区分：本方案未配置买入看涨腿，不提供采购成本上限；"
                    "现有买入看跌腿用于销售回款下行保护，采购成本在高位仍随行就市。"
                )
            else:
                first = "第一，边界需按实际结构判断：本方案未提供采购成本上限，采购成本在高位仍随行就市。"
        elif (not input_cost) and not scope["has_floor"]:
            if facts.has_buy_call:
                first = (
                    "第一，保护方向需区分：本方案未配置买入看跌腿，不提供销售回款下限；"
                    "现有买入看涨腿用于采购成本上行保护，销售回款在低位仍随行就市。"
                )
            else:
                first = "第一，边界需按实际结构判断：本方案未提供销售回款下限，回款在低位仍随行就市。"
        else:
            first = (
                f"第一，边界可控：保护腿把有效{'成本带上沿' if input_cost else '回款带下沿'}锁定在"
                f"{_ph('effective_cost_upper') if input_cost else _ph('effective_cost_lower')}，"
                f"避免价格持续向不利方向运行侵蚀毛利。"
            )
        if facts.is_futures_only:
            second = (
                "第二，锁定价格但放弃有利波动：期货腿把价格固定在开仓水平，"
                "代价是价格向有利方向运行时无法获得额外收益，并需按交易规则缴纳保证金、应对追加保证金。"
            )
            cost_bits = []
            if _has(x, "net_premium"):
                cost_bits.append(f"净权利金为{_ph('net_premium')}")
            if _has(x, "monthly_management_cost"):
                cost_bits.append(f"月度管理成本为{_ph('monthly_management_cost')}")
            if _has(x, "liquidity_peak"):
                cost_bits.append(f"资金峰值为{_ph('liquidity_peak')}")
            third = "第三，成本可预期：期货模式不支付期权权利金，" + "，".join(cost_bits) + "。"
        else:
            if facts.has_sell_leg:
                second = (
                    f"第二，有利方向保留但让渡部分收益：价格回到执行价以内时，{cost_word}随行改善，企业仍享有现货市场的有利变动；"
                    f"卖出腿只在{_ph('effective_cost_lower') if input_cost else _ph('effective_cost_upper')}附近以承接义务的方式让渡部分收益。"
                )
            else:
                second = (
                    f"第二，有利方向保留：价格回到执行价以内时，{cost_word}随行改善，企业仍享有现货市场的有利变动；"
                    "本方案仅包含买入期权腿，到期前只承担已支付权利金，不存在额外行权义务。"
                )
            bits = []
            if _has(x, "net_premium"):
                bits.append(f"净权利金{_ph('net_premium')}")
            if _has(x, "monthly_management_cost"):
                bits.append(f"月度管理成本{_ph('monthly_management_cost')}")
            cost_text = "与".join(bits)
            tail = []
            if _has(x, "premium_budget"):
                tail.append(f"权利金上限为{_ph('premium_budget')}")
            if _has(x, "liquidity_peak") and _has(x, "liquidity_budget"):
                tail.append(f"资金峰值{_ph('liquidity_peak')}低于资金上限{_ph('liquidity_budget')}")
            if facts.multi and _has(x, "worst_saving_vs_baseline"):
                tail.append(f"相对不新增套保，最差经营贡献改善{_ph('worst_saving_vs_baseline')}")
            elif _has(x, "pessimistic_saving"):
                tail.append(f"悲观情景下相对无对冲形成{_ph('pessimistic_saving')}的现金流改善")
            third = "第三，管理成本可承受：" + (cost_text or "成本边界清晰") + (
                "，" + "；".join(tail) if tail else ""
            ) + "。"

    if facts.is_baseline or facts.is_futures_only:
        note = f"关键指标见下表。本方案不涉及期权权利金；"
        if _has(x, "funding_cost"):
            note += f"当前资金成本为{_ph('funding_cost')}；"
        if _has(x, "monthly_management_cost"):
            note += f"月度管理成本为{_ph('monthly_management_cost')}。"
        note += "资金成本按上游提供的利率与期限计算，上游未提供利率时按零计并予以标注。"
    elif facts.has_sell_leg:
        note = (
            "关键指标见下表。报价口径上，净权利金按买入期权支出减卖出期权收入计算；"
            f"月度管理成本等于净权利金加上权利金资金成本，当前资金成本为{_ph('funding_cost')}。"
            "资金成本按上游提供的利率与期限计算，上游未提供利率时按零计并予以标注。"
        )
    else:
        note = (
            "关键指标见下表。报价口径上，净权利金按实际买入期权支出计算；"
            f"月度管理成本等于净权利金加上权利金资金成本，当前资金成本为{_ph('funding_cost')}。"
            "资金成本按上游提供的利率与期限计算，上游未提供利率时按零计并予以标注。"
        )
    out = [
        _claim("S01.1", lead, role="lead", claim_type="MODEL_INTERPRETATION"),
        _claim("S01.1", advice),
    ]
    selection = _selection_sentence(x)
    if selection:
        out.append(_claim("S01.1", selection, claim_type="MODEL_INTERPRETATION"))
    domination = _domination_sentence(x)
    if domination:
        out.append(_claim("S01.1", domination))
    out.extend([
        _claim("S01.1", first),
        _claim("S01.1", second),
        _claim("S01.1", third),
        _claim("S01.2", note, claim_type="MODEL_INTERPRETATION"),
    ])
    return out


def _s02(x: dict) -> list[dict]:
    u, multi = x["underlying"], x["multi"]
    input_cost = x["direction"] == DirectionCode.INPUT_COST
    out = [
        _claim("S02.1", (
            f"本章把价格波动翻译成可管理的目标：先判断企业在{u}上的天然头寸，"
            f"再用历史高低点、当前价位与波动水平量化威胁，最后锁定要管理的边界。"
        ), role="lead", claim_type="MODEL_INTERPRETATION"),
    ]
    if multi:
        out.append(_claim("S02.1", (
            f"企业的风险来自{u}价格与采购、销售定价窗口的错配。近端销售价格随行就市，价格下跌会压低回款；"
            f"远端采购仍按浮动价结算，价格上涨会抬高支出。不同期间方向相反，不能直接抵销；"
            f"当前各期净敏感量为近端{_ph('near_exposure')}与远端{_ph('far_exposure')}，"
            f"远端已计入存量保护{_ph('existing_protection')}。"
        )))
    elif input_cost:
        out.append(_claim("S02.1", (
            f"企业是{u}的天然多头（成本端敞口）：销售价格难以及时传导，原料采购按浮动价结算，"
            f"价格上涨直接抬高采购支出并压缩毛利。"
        )))
    else:
        out.append(_claim("S02.1", (
            f"企业是{u}的天然多头（收入端敞口）：售价随行就市而成本相对刚性，"
            f"价格下跌直接压低收入并压缩毛利。"
        )))
    has_iv = "implied_volatility" in x["lift"]
    spot_bit = f"现价为{_ph('spot_price')}，" if "spot_price" in x["lift"] else ""
    futures_bit = f"期货价为{_ph('futures_price')}，" if "futures_price" in x["lift"] else ""
    iv_bit = f"隐含波动率为{_ph('implied_volatility')}。" if has_iv else "当前未提供隐含波动率，正文以历史行情区间刻画波动。"
    if input_cost:
        out.append(_claim("S02.1", (
            f"以历史行情衡量，{u}区间高点为{_ph('price_high')}、低点为{_ph('price_low')}，"
            f"{spot_bit}历史振幅为{_ph('price_amplitude')}，{futures_bit}{iv_bit}若不管理，价格运行至历史高点时单位采购成本将升至"
            f"{_ph('price_high')}，这正是需要设置成本上沿的原因。"
        )))
    else:
        out.append(_claim("S02.1", (
            f"以历史行情衡量，{u}区间高点为{_ph('price_high')}、低点为{_ph('price_low')}，"
            f"{spot_bit}历史振幅为{_ph('price_amplitude')}，{futures_bit}{iv_bit}若不管理，价格回落至历史低点时单位销售回款将降至"
            f"{_ph('price_low')}，这正是需要设置回款下沿的原因。"
        )))
    out.extend([
        _claim("S02.1", (
            "真正要解决的不是方向判断，而是两类诉求的张力：要锁住不利方向的边界，又不想放弃价格向有利方向变动时的收益；"
            "保护越强，权利金越高或让渡的有利波动越多，二者不可兼得。"
        ), claim_type="MODEL_INTERPRETATION"),
        _claim("S02.2", (
            (
                f"据此把管理目标写成三条可检验的标准：一是{'成本上限可控' if input_cost else '回款下限可控'}，"
                f"{'有效成本带上沿' if input_cost else '有效回款带下沿'}为"
                f"{_ph('effective_cost_upper') if input_cost else _ph('effective_cost_lower')}；"
                if _protection_scope(x)["has_cap" if input_cost else "has_floor"] else
                f"据此把管理目标写成三条可检验的标准：一是方向匹配，本方案未提供"
                f"{'采购成本上限' if input_cost else '销售回款下限'}，"
                f"{'有效成本带参考上沿' if input_cost else '有效回款带参考下沿'}为"
                f"{_ph('effective_cost_upper') if input_cost else _ph('effective_cost_lower')}；"
            )
            + "二是有利方向收益保留，价格回到执行价以内时仍随行改善；"
            + f"三是管理成本足够低，月度管理成本{_ph('monthly_management_cost')}"
            + (f"，资金峰值{_ph('liquidity_peak')}不超过资金上限{_ph('liquidity_budget')}" if multi else "")
            + "。"
        )),
        _claim("S02.2", (
            f"方案成立的前提需要确认：其一，采购或销售数量与定价窗口可核对，月采购敞口按{_ph('monthly_exposure')}核算；"
            f"其二，期权标的对应期货合约价，与现货价之间存在基差，当前基差为{_ph('basis')}；"
            f"其三，合同条款、保证金与授信安排允许持有到期，成交以交易台报价确认为准。"
        )),
        _claim("S02.2", (
            f"此外，若价格先向不利方向运行再反转，或基差显著走阔，保护腿的结算与现货采购付款可能在时间上错配；"
            f"这一情形需要靠到期结算安排与分期分批操作来管理，不能只依赖单一估值日的测算。"
        ), claim_type="MODEL_INTERPRETATION"),
    ])
    return out


def _s03(x: dict) -> list[dict]:
    u, s, multi = x["underlying"], x["structure"], x["multi"]
    facts = x["facts"]
    lift = x["lift"]
    market_bits = []
    if "spot_price" in lift:
        market_bits.append(f"现货价为{_ph('spot_price')}")
    if "futures_price" in lift:
        market_bits.append(f"期货价为{_ph('futures_price')}")
    if "basis" in lift:
        market_bits.append(f"基差为{_ph('basis')}")
    if "implied_volatility" in lift:
        market_bits.append(f"隐含波动率为{_ph('implied_volatility')}")
    market_text = "，".join(market_bits) + "；" if market_bits else ""
    out = [
        _claim("S03.1", "本章盘点可用工具与基准数据，统一后文比较的口径与时点。",
               role="lead", claim_type="MODEL_INTERPRETATION"),
        _claim("S03.1", (
            "可用工具包括期货、香草期权、场外领口、障碍期权与亚式期权，以及现货采购本身。"
            "期货按线性盯市，无权利金但需缴纳保证金并放弃有利波动；香草期权支付权利金换取按执行价行权；"
            "领口以卖出看跌的权利金收入补贴买入看涨支出；障碍与亚式期权按路径或均价条件结算，权利金通常更低。"
        ), claim_type="MODEL_INTERPRETATION"),
        _claim("S03.1", (
            f"基准数据来自估值日快照：{u}{market_text}"
            f"历史行情区间高点为{_ph('price_high')}、低点为{_ph('price_low')}，历史振幅为{_ph('price_amplitude')}。"
        )),
        _claim("S03.1", (
            "口径差异需要特别提示：期权标的为期货合约价，与现货价并不同一，基差变化会改变套保的实际有效成本；"
            "报价为估值日仿真口径，实际成交以交易台报价确认为准。"
        ), claim_type="MODEL_INTERPRETATION"),
        _claim("S03.1", (
            (
                f"对本场景而言，{s}作为不新增套保的比较基准，不新增合约腿与覆盖数量。"
                if facts.is_baseline else
                f"对本场景而言，{s}作为参考方案展示，名义覆盖量按{_ph('covered_quantity')}控制，"
                f"覆盖率{_ph('hedge_ratio')}；本轮尚未指定主推方案，结果仅用于比较。"
                if facts.is_compare_only else
                f"对本场景而言，{s}各合约腿期限与对应业务窗口对齐，"
                f"名义覆盖量按{_ph('covered_quantity')}控制，覆盖率{_ph('hedge_ratio')}。"
            )
            + ((f"远端未覆盖量{_ph('far_gap')}另需安排。" if "far_gap" in lift and not facts.is_baseline and multi else ""))
        )),
    ]
    return out


def _s04(x: dict) -> list[dict]:
    multi = x["multi"]
    out = [
        _claim("S04.1", "本章按成本结构、优势与局限横向比较采购与对冲模式，给出工具族的初判。",
               role="lead", claim_type="MODEL_INTERPRETATION"),
    ]
    if multi:
        base_pre = x["base"]["prefix"]
        fut_pre = x["futures"].get("prefix") or ""
        alt_pre = x["alt"].get("prefix") or ""
        limits = _limit_bits(x)
        limit_text = "、".join(limits) if limits else "预算与覆盖约束"
        if not fut_pre and not alt_pre:
            out.extend([
                _claim("S04.1", (
                    f"不新增套保（基准）不占用权利金与保证金，保留全部有利波动，但不设成本上沿，"
                    f"最差经营贡献为{{{{mr:CALC-MULTI.{base_pre}worst}}}}。"
                )),
                _claim("S04.1", (
                    f"本轮在{limit_text}下，除不新增套保（基准）外没有其他可行备选，"
                    "期货与组合结构均未通过约束筛选，因此本章不对模式作优劣比较，仅说明不新增套保的取舍。"
                )),
                _claim("S04.1", (
                    "不新增套保的限制是价格风险完整保留，且不设成本边界；"
                    "待预算或覆盖约束放宽后，需重新测算期货与期权结构再作比较。"
                )),
            ])
            return out
        compare_role = _compare_role(x)
        alt_desc = f"{compare_role}{x['alt_label']}（来源：{x['alt_source'] or '按最差经营贡献选取'}）"
        ac = x.get("alt_compare") or {}
        alt_coverage = ac.get("alt_period_text") or "部分期间"
        out.extend([
            _claim("S04.1", (
                f"不新增套保（基准）不占用权利金与保证金，保留全部有利波动，但不设成本上沿，"
                f"最差经营贡献为{{{{mr:CALC-MULTI.{base_pre}worst}}}}。"
            )),
            _claim("S04.1", (
                f"期货模式以线性头寸锁定远端采购价，权利金支出为{{{{mr:CALC-MULTI.{fut_pre}premium}}}}，"
                f"资金峰值为{{{{mr:CALC-MULTI.{fut_pre}peak}}}}，最差经营贡献为{{{{mr:CALC-MULTI.{fut_pre}worst}}}}；"
                f"其优势是成本结构简单，代价是放弃价格下行的全部收益并承担追加保证金压力。"
            ) if fut_pre else
            "期货模式以线性头寸锁定采购价，无权利金支出，需承担追加保证金压力并放弃价格下行的全部收益。"),
            _claim("S04.1", (
                f"{alt_desc}覆盖{alt_coverage}，最差经营贡献为{{{{mr:CALC-MULTI.{alt_pre}worst}}}}，"
                f"权利金占用为{{{{mr:CALC-MULTI.{alt_pre}premium}}}}，"
                f"资金峰值为{{{{mr:CALC-MULTI.{alt_pre}peak}}}}；其取舍需结合覆盖期间、保护方向与资金占用判断。"
            ) if alt_pre else
            "单腿期权以支付权利金换取单向保护，结构直观，但时间价值使权利金占用高于组合结构。"),
            _claim("S04.1", (
                f"组合结构通过卖出腿收入补贴买入腿支出，降低净权利金，并以实物背景承接卖出腿义务；"
                "若结构中包含卖出腿，其权利金收入可补贴买入腿支出并降低净权利金，"
                "同时以实物背景承接卖出腿义务，让渡部分有利波动，且对执行价与保护数量匹配要求更高。"
                + (
                    f"综合成本上限、有利方向保留与管理成本三项标准，本轮以{x['structure']}作为比较对象；"
                    if x["is_compare_only"] else
                    f"综合成本上限、有利方向保留与管理成本三项标准，模型首选为{x['primary_label']}，"
                    f"当前展示为人工指定方案，比较结论仅作参考；"
                    if x["selection_kind"] == "manual" and x.get("primary_label") else
                    f"综合成本上限、有利方向保留与管理成本三项标准，当前展示为模型备选，模型首选为{x['primary_label']}；"
                    if x["selection_kind"] == "model_alternative" and x.get("primary_label") else
                    f"综合成本上限、有利方向保留与管理成本三项标准，初判倾向{x['structure']}；"
                )
                + f"该判断的边界是方案期间与业务窗口匹配、权利金与资金峰值均在上限以内，"
                f"若只覆盖单一窗口，则单腿或期货模式的可比性上升。"
            )),
        ])
    else:
        out.extend([
            _claim("S04.1", (
                f"不新增套保（基准）不占用权利金与保证金，保留全部有利波动，但不设成本上限，"
                f"极端价格下单位采购成本可升至{_ph('price_high')}。"
            )),
            _claim("S04.1", (
                f"期货模式以线性头寸锁定价格，无权利金支出，资金占用体现为保证金；"
                f"其优势是条款简单，局限是完全放弃有利波动并需应对追加保证金，"
                f"当采购结算价与期货合约价之间的基差{_ph('basis')}走阔时，实际锁价效果也会偏离。"
            )),
            _claim("S04.1", (
                f"单腿期权以支付权利金换取单向保护，买入看涨可封顶采购成本，买入看跌可保底销售回款；"
                f"若只看保护效率，单腿方案简单直观，其代价是权利金占用高于组合结构，"
                f"在波动率处于高位时时间价值对成本的影响更明显。"
            ), claim_type="MODEL_INTERPRETATION"),
            _claim("S04.1", (
                f"组合结构通过卖出腿收入补贴买入腿支出，降低净权利金，并以实物背景承接卖出腿义务；"
                f"其局限是让渡部分有利波动。综合成本上限、有利方向保留与管理成本三项标准，"
                + (f"本轮以{x['structure']}作为比较对象。" if x["is_compare_only"]
                   else f"初判倾向{x['structure']}。")
            ), claim_type="MODEL_INTERPRETATION"),
        ])
    return out


def _s05(x: dict) -> list[dict]:
    multi, u = x["multi"], x["underlying"]
    facts = x["facts"]
    subject = x["subject"]
    s = x["structure"]
    input_cost = x["direction"] == DirectionCode.INPUT_COST
    band_low = _ph("effective_cost_lower")
    band_high = _ph("effective_cost_upper")
    out = [
        _claim("S05.1", "本章解释展示结构的收益与义务如何分布、成本在哪里被压缩，并核对结算口径。",
               role="lead", claim_type="MODEL_INTERPRETATION"),
    ]
    if facts.is_baseline:
        out.append(_claim("S05.1", (
            f"{subject}为{s}，不新增套保，不支付期权权利金，也不锁定价格边界；"
            f"有效成本带按现货基准展示为{band_low}至{band_high}。价格向有利或不利方向变动均完整保留。"
        )))
    elif facts.is_futures_only:
        locked = band_high if input_cost else band_low
        out.append(_claim("S05.1", (
            f"{subject}{s}不支付期权权利金，按期货开仓价锁定单位成本，"
            f"有效成本带上下沿重合于{locked}；其代价是价格向有利方向变动时无法获得额外收益，"
            "并需按交易规则缴纳保证金与应对追保。"
        )))
    elif facts.has_option_legs:
        legs_text = _legs_sentence(x, with_price=True)
        scope = _protection_scope(x)
        band_scope = "有效成本带参考区间" if (input_cost and not scope["has_cap"]) else (
            "有效回款带参考区间" if (not input_cost and not scope["has_floor"]) else
            f"有效{'成本带' if input_cost else '回款带'}边界")
        if facts.has_sell_leg:
            out.append(_claim("S05.1", (
                f"{subject}{s}由以下合约腿组成：{legs_text}。"
                f"{band_scope}为{band_low}至{band_high}；"
                "卖出腿以义务换取权利金收入，其义务在触发时真实存在。"
            )))
        else:
            out.append(_claim("S05.1", (
                f"{subject}{s}由以下合约腿组成：{legs_text}。"
                f"{band_scope}为{band_low}至{band_high}；"
                "该结构仅包含买入期权腿，支付的权利金构成固定成本，不存在额外行权义务。"
            )))
    else:
        out.append(_claim("S05.1", (
            f"{subject}{s}未配置新增合约腿，按现货随行就市管理，有效边界展示为{band_low}至{band_high}。"
        )))

    if facts.is_baseline:
        cost_text = "不新增套保不产生期权权利金与新增管理费用，基准保留全部价格波动。"
        if _has(x, "monthly_management_cost"):
            cost_text += f"按当前口径，月度管理成本为{_ph('monthly_management_cost')}。"
    elif facts.is_futures_only:
        cost_text = (
            f"期货模式不产生期权权利金，净权利金为{_ph('net_premium')}，"
            f"月度管理成本为{_ph('monthly_management_cost')}，主要体现为保证金占用与资金成本；"
            "其成本优化空间有限，主要优势在于条款透明与成交流动性。"
        )
    elif facts.has_sell_leg:
        parts = []
        if facts.has_buy_call:
            parts.append(f"买入看涨支出合计{_ph('call_cost_total')}")
        if facts.has_buy_put:
            parts.append(f"买入看跌支出合计{_ph('put_cost_total')}")
        if facts.has_sell_put:
            parts.append(f"卖出看跌收入合计{_ph('put_income_total')}")
        if facts.has_sell_call and _has(x, "call_income_total"):
            parts.append(f"卖出看涨收入合计{_ph('call_income_total')}")
        prefix = "、".join(parts) + "；" if parts else ""
        if facts.has_barrier:
            prefix += "部分保护腿含障碍条款，需按观察条件判断触发；"
        if facts.has_collar:
            prefix += f"同一产品与期间的买卖腿数量匹配，领口净权利金为{_ph('collar_net_premium')}；"
        cost_text = (
            f"成本由实际合约腿构成：{prefix}全方案净权利金为{_ph('net_premium')}，"
            f"月度管理成本为{_ph('monthly_management_cost')}。"
        )
    elif facts.has_option_legs:
        parts = []
        if facts.has_buy_call:
            parts.append(f"买入看涨支出合计{_ph('call_cost_total')}")
        if facts.has_buy_put:
            parts.append(f"买入看跌支出合计{_ph('put_cost_total')}")
        prefix = "、".join(parts) + "；" if parts else ""
        cost_text = (
            f"结构成本由买入期权腿权利金构成：{prefix}净权利金为{_ph('net_premium')}，"
            f"月度管理成本为{_ph('monthly_management_cost')}。该结构仅包含买入期权腿，"
            "只承担已支付权利金，代价是权利金支出没有额外收入抵扣。"
        )
    else:
        cost_text = "当前方案未配置新增合约腿，不产生新增权利金支出。"
    out.append(_claim("S05.1", cost_text))

    out.extend([
        _claim("S05.1", (
            "下表汇总展示结构的成本构成与有效边界，并与期货锁定方式对照。"
        ), claim_type="MODEL_INTERPRETATION"),
        _claim("S05.1", (
            (
                "本轮仅基准可行，无其他对照方案，故不列示相对基准、期货或备选的节省额比较。"
                if not x["futures"].get("prefix") and not x["alt"].get("prefix") else
                "节省额比较把"
                + "、".join(
                    ["相对不新增套保"]
                    + (["相对期货"] if x["futures"].get("prefix") else [])
                    + (["相对最接近备选"] if x["alt"].get("prefix") else [])
                )
                + "的改善折算为月均口径，便于与月度经营预算比较。"
            )
            if multi else
            "三层节省按三类情景相对不新增套保的节约额折算月均口径，便于与月度经营预算比较。"
        ), claim_type="MODEL_INTERPRETATION"),
    ])
    if facts.is_baseline:
        settle = "结算口径上，不新增套保不涉及新增合约结算安排，价格风险按实际采购与销售合同执行。"
    elif facts.is_futures_only:
        settle = (
            "结算口径上，期货腿按逐日盯市结算；估值日前的历史行情不参与确定可行方案，"
            "结算时以到期条款与交易台确认的观察价为准。"
        )
    else:
        extra = []
        if facts.has_barrier:
            extra.append("含障碍条款的腿按观察条件判断是否触发")
        if facts.has_asian:
            extra.append("亚式腿按观察期均价结算")
        settle = (
            "结算口径上，各实际合约腿按对应业务窗口与到期条款分别结算"
            + ("；" + "；".join(extra) if extra else "")
            + "。有期权腿的按到期条款现金结算，有期货腿的按逐日盯市结算。"
            "估值日前的历史行情不参与确定可行方案，结算时以到期条款与交易台确认的观察价为准。"
        )
    out.append(_claim("S05.2", settle, claim_type="MODEL_INTERPRETATION"))
    if facts.is_baseline:
        basis_note = (
            f"另需注意，现货与期货之间的基差{_ph('basis')}变动会使实际采购或销售价格偏离参考口径；"
            f"若基差显著走阔，应复核{ u }实际合同定价与预算假设是否匹配。"
        )
    elif facts.is_futures_only:
        basis_note = (
            f"另需注意，期货合约价与现货价之间的基差{_ph('basis')}变动会使实际锁定效果偏离模型值；"
            f"若基差显著走阔，应复核开仓价格与数量是否仍与{ u }采购或销售合同匹配。"
        )
    else:
        basis_note = (
            f"另需注意，期权标的为期货合约价，基差{_ph('basis')}的变动会使实际有效成本偏离模型值；"
            f"若基差显著走阔，应复核执行价与保护数量是否仍与{ u }采购或销售合同匹配。"
        )
    out.append(_claim("S05.2", basis_note))
    pricing_note = _pricing_disclosure_sentence(x)
    if pricing_note:
        out.append(_claim("S05.2", pricing_note, claim_type="MODEL_INTERPRETATION"))
    return out


def _s06(x: dict) -> list[dict]:
    facts = x["facts"]
    futures_only = facts.is_futures_only
    baseline = facts.is_baseline
    if baseline:
        first = (
            "逐腿报价见下表。本方案为不新增套保（基准），不新增合约腿，不产生期权权利金"
            + (f"，月度管理成本为{_ph('monthly_management_cost')}。" if _has(x, "monthly_management_cost") else "。")
        )
        second = "换算口径为：不新增套保不产生期权权利金与新增管理费用，成交、保证金比例与结算价均不适用。"
        role = "风险角色对应上，不新增套保不涉及新增合约腿，不产生买入或卖出期权义务，价格风险按实际采购与销售合同承担。"
    elif futures_only:
        first = (
            f"逐腿报价见下表。本方案为期货套保，不产生期权权利金，全方案净权利金为{_ph('net_premium')}，"
            f"单位净成本为{_ph('unit_net_cost')}，月度管理成本为{_ph('monthly_management_cost')}。"
        )
        second = (
            f"换算口径为：期货模式不涉及期权权利金，月度管理成本为{_ph('monthly_management_cost')}，"
            f"主要体现为保证金占用与资金成本；成交、保证金比例与结算价以交易台最终报价确认为准。"
        )
        role = (
            "风险角色对应上，期货头寸按开仓价线性锁定价格，同时放弃价格向有利方向变动的全部收益，"
            "并按交易规则缴纳保证金、应对追加保证金。"
        )
    else:
        pieces = []
        if facts.has_buy_call:
            pieces.append(f"买入看涨支出合计{_ph('call_cost_total')}")
        if facts.has_buy_put:
            pieces.append(f"买入看跌支出合计{_ph('put_cost_total')}")
        if facts.has_sell_put:
            pieces.append(f"卖出看跌收入合计{_ph('put_income_total')}")
        if facts.has_sell_call and _has(x, "call_income_total"):
            pieces.append(f"卖出看涨收入合计{_ph('call_income_total')}")
        detail = ("，其中" + "、".join(pieces)) if pieces else ""
        first = (
            f"逐腿报价见下表。{x['subject']}{x['structure']}单位净权利金为{_ph('unit_net_cost')}，"
            f"全方案净权利金为{_ph('net_premium')}{detail}，月度管理成本为{_ph('monthly_management_cost')}。"
        )
        formula = (
            "净权利金等于买入期权支出减去卖出期权收入"
            if facts.has_sell_leg else
            "净权利金等于买入期权支出合计"
        )
        second = (
            f"换算口径为：{formula}；月度管理成本等于净权利金加上权利金资金成本，"
            f"当前资金成本为{_ph('funding_cost')}，月度管理成本为{_ph('monthly_management_cost')}。"
            "成交、保证金比例与结算价以交易台最终报价确认为准。"
        )
        roles = _legs_sentence(x)
        role = (
            "风险角色对应上，" + roles + "。"
            + ("卖出腿义务在触发时真实存在，需以对应现货背景承接。" if facts.has_sell_leg
               else "本方案仅包含买入期权腿，只承担已支付权利金，不存在额外行权义务。")
        )
    return [
        _claim("S06.1", "本章逐腿列示报价与风险角色，说明净权利金和月度管理成本的换算口径。",
               role="lead", claim_type="MODEL_INTERPRETATION"),
        _claim("S06.1", first),
        _claim("S06.2", second),
        _claim("S06.2", role, claim_type="MODEL_INTERPRETATION"),
    ]


def _s07_boundary_sentence(x: dict) -> str:
    facts = x["facts"]
    input_cost = x["direction"] == DirectionCode.INPUT_COST
    subject = x["subject"]
    scope = _protection_scope(x)
    if input_cost:
        if scope["has_cap"]:
            return (
                f"在上沿{_ph('effective_cost_upper')}以上，{subject}把采购成本封顶；"
                + (f"在下沿{_ph('effective_cost_lower')}附近，有效成本不再随价格下移，这是卖出腿义务的代价。"
                   if facts.has_sell_leg else
                   f"在下沿{_ph('effective_cost_lower')}以下，成本随行下移，但仍包含已支付权利金。")
            )
        if facts.has_buy_put:
            return (
                f"本方案未配置买入看涨腿，不提供采购成本上限；现有买入看跌腿用于销售回款下行保护，"
                f"在采购成本口径下高位成本仍随行就市，上沿{_ph('effective_cost_upper')}仅为参考边界，不代表采购成本上限。"
            )
        return (
            f"本方案未提供采购成本上限，在采购成本口径下高位成本仍随行就市，"
            f"上沿{_ph('effective_cost_upper')}仅为参考边界，不代表采购成本上限。"
        )
    if scope["has_floor"]:
        return (
            f"在下沿{_ph('effective_cost_lower')}以下，{subject}把销售回款保底；"
            + (f"在上沿{_ph('effective_cost_upper')}附近，回款不再随价格上移，这是卖出腿义务的代价。"
               if facts.has_sell_leg else
               f"在上沿{_ph('effective_cost_upper')}以上，回款随行上移，但仍包含已支付权利金。")
        )
    if facts.has_buy_call:
        return (
            f"本方案未配置买入看跌腿，不提供销售回款下限；现有买入看涨腿用于采购成本上行保护，"
            f"在销售回款口径下低位回款仍随行就市，下沿{_ph('effective_cost_lower')}仅为参考边界，不代表销售回款下限。"
        )
    return (
        f"本方案未提供销售回款下限，在销售回款口径下低位回款仍随行就市，"
        f"下沿{_ph('effective_cost_lower')}仅为参考边界，不代表销售回款下限。"
    )


def _s07_grid_sentence(x: dict) -> str:
    facts = x["facts"]
    input_cost = x["direction"] == DirectionCode.INPUT_COST
    if facts.is_baseline:
        return "不新增套保在价格向不利方向变动时完整承受全部成本变化。"
    if facts.is_futures_only:
        return ""
    scope = _protection_scope(x)
    if input_cost and not scope["has_cap"]:
        if facts.has_buy_put:
            return (
                "本方案买入看跌用于销售回款下行保护，并非采购成本上限工具；"
                "在采购成本口径下，价格走低时买入看跌的赔付使表内单位成本低于无对冲，"
                "但价格走高时采购成本仍随行就市。"
            )
        return "本方案未提供采购成本上限，价格走高时采购成本仍随行就市。"
    if (not input_cost) and not scope["has_floor"]:
        if facts.has_buy_call:
            return (
                "本方案买入看涨用于采购成本上行保护，并非销售回款下限工具；"
                "价格走高时买入看涨的赔付使表内销售回款高于无对冲，"
                "但价格走低时销售回款仍随行就市。"
            )
        return "本方案未提供销售回款下限，价格走低时销售回款仍随行就市。"
    if input_cost:
        return (
            "价格向不利方向走高时，保护腿的效果越明显；"
            "价格低于下沿时，展示结构成本不低于无对冲，体现为让渡的有利波动。"
        )
    return (
        "价格向不利方向走低时，保护腿的效果越明显；"
        "价格高于上沿时，展示结构回款不高于无对冲，体现为让渡的有利波动。"
    )


def _s07(x: dict) -> list[dict]:
    multi = x["multi"]
    facts = x["facts"]
    input_cost = x["direction"] == DirectionCode.INPUT_COST
    cost_label = "单位采购成本" if input_cost else "单位销售回款"
    subject = x["subject"]
    out = [
        _claim("S07.1", "本章把价格区间铺开到历史高低点之外，检验各结构的单位有效成本与经营贡献是否稳健。",
               role="lead", claim_type="MODEL_INTERPRETATION"),
        _claim("S07.1", (
            f"价格区间取历史低点{_ph('price_low')}与高点{_ph('price_high')}，并向两端各留缓冲，"
            f"形成五档价格：{_ph('price_level_1')}、{_ph('price_level_2')}、{_ph('price_level_3')}、"
            f"{_ph('price_level_4')}、{_ph('price_level_5')}。"
        )),
        _claim("S07.1", (
            f"五档价格下，无对冲的{cost_label}依次为{_ph('unit_cost_unhedged_1')}、{_ph('unit_cost_unhedged_2')}、"
            f"{_ph('unit_cost_unhedged_3')}、{_ph('unit_cost_unhedged_4')}、{_ph('unit_cost_unhedged_5')}；"
            f"{subject}依次为{_ph('unit_cost_plan_1')}、{_ph('unit_cost_plan_2')}、{_ph('unit_cost_plan_3')}、"
            f"{_ph('unit_cost_plan_4')}、{_ph('unit_cost_plan_5')}。"
            + _s07_grid_sentence(x)
        )),
        _claim("S07.1", (
            "不新增套保不锁定价格边界，各价位单位成本与无对冲一致，价格向有利或不利方向均完整波动。"
            if facts.is_baseline else
            "展示结构为期货套保，有效成本带上下沿重合，各价位单位成本均锁定在同一水平，"
            "价格向有利方向运行时无法获得额外收益。" if facts.is_futures_only else
            _s07_boundary_sentence(x)
        )),
        _claim("S07.1", (
            f"期货锁定在各价位给出同一{cost_label}{_ph('unit_cost_futures_1')}，在高于上沿的价格区间内期货{cost_label}可能更低，"
            f"但期货同时放弃了价格向有利方向运行时的全部好处；热力图按价格与结构两个维度展示这一差异。"
        )),
        _claim("S07.2", (
            (
                "剩余风险包括三类：一是价格波动风险完整保留，基准未提供新增覆盖；"
                if facts.is_baseline else
                f"剩余风险包括三类：一是覆盖不足，整体覆盖率为{_ph('hedge_ratio')}，未覆盖部分仍随行情波动"
                + (f"，远端尚有{_ph('far_gap')}未覆盖"
                   if multi and "far_gap" in x["lift"] and not facts.is_baseline else "")
                + "；"
            )
            + f"二是基差{_ph('basis')}变动导致期货价与现货价偏离；三是到期日与{'采购' if input_cost else '销售'}结算日错配。"
            f"上述风险需在复核与执行环节持续跟踪。"
        )),
    ]
    for sentence in _dynamic_disclosure_sentences(x):
        out.append(_claim("S07.2", sentence, claim_type="MODEL_INTERPRETATION"))
    return out


def _s08(x: dict) -> list[dict]:
    multi = x["multi"]
    facts = x["facts"]
    subject = x["subject"]
    alt_pre = x["alt"].get("prefix") or ""
    compare_role = _compare_role(x)
    ac = x.get("alt_compare") or {}
    limits = _limit_bits(x)
    limit_text = "、".join(limits) if limits else "预算与覆盖约束"
    out = [
        _claim("S08.1", "本章把展示方案与备选方案逐项对照，明确备选占优维度，并把实施决策留给内部审批。",
               role="lead", claim_type="MODEL_INTERPRETATION"),
    ]
    if multi:
        if not alt_pre:
            out.append(_claim("S08.1", (
                f"本轮在{limit_text}下仅不新增套保（基准）可行，没有其他可行备选，因此不作备选对照。"
            )))
            out.append(_claim("S08.1", (
                "基准保留全部价格波动，不占用权利金与保证金，但不设成本边界；"
                "限制来自预算与覆盖约束，待约束放宽后需重新测算其他结构。"
            ), claim_type="MODEL_INTERPRETATION"))
        else:
            selection = _selection_sentence(x, with_label=True)
            if selection and x.get("selection_kind") in ("manual", "model_alternative"):
                out.append(_claim("S08.1", selection, claim_type="MODEL_INTERPRETATION"))
            alt_desc = f"{compare_role}{x['alt_label']}（来源：{x['alt_source'] or '按最差经营贡献选取'}）"
            out.append(_claim("S08.1", (
                f"{alt_desc}。对照显示：{subject}最差经营贡献为{_ph('worst_contribution')}，"
                f"{alt_desc}为{{{{mr:CALC-MULTI.{alt_pre}worst}}}}；{subject}权利金占用为{_ph('net_premium')}，"
                f"{alt_desc}为{{{{mr:CALC-MULTI.{alt_pre}premium}}}}；{subject}资金峰值为{_ph('liquidity_peak')}，"
                f"{alt_desc}为{{{{mr:CALC-MULTI.{alt_pre}peak}}}}。"
            )))
            if ac:
                cov_text = (
                    f"{compare_role}覆盖{ac['alt_period_text']}，多于{subject}的{ac['focus_period_text']}"
                    if ac.get("coverage") == "alt" else
                    f"{subject}覆盖{ac['focus_period_text']}，多于{compare_role}的{ac['alt_period_text']}"
                    if ac.get("coverage") == "focus" else
                    f"两者均覆盖{ac['focus_period_text']}"
                    if ac.get("coverage") == "tie" else
                    f"{subject}覆盖{ac['focus_period_text']}，{compare_role}覆盖{ac['alt_period_text']}，覆盖窗口不同"
                )
                out.append(_claim("S08.1", (
                    f"对照结果：覆盖期间{cov_text}；"
                    f"{_winner_phrase('最差经营贡献', ac.get('worst', 'tie'))}；"
                    f"{_winner_phrase('权利金占用', ac.get('premium', 'tie'))}；"
                    f"{_winner_phrase('资金峰值', ac.get('peak', 'tie'))}。"
                ), claim_type="MODEL_INTERPRETATION"))
            else:
                out.append(_claim("S08.1", (
                    "对照方案量化字段不完整，仅列示已披露指标，需人工复核覆盖期间与占优维度。"
                ), claim_type="MODEL_INTERPRETATION"))
    else:
        out.append(_claim("S08.1", (
            "本数据包未提供备选方案的量化结果，本节仅就主推结构与基准、期货模式做定性对照。"
        ), claim_type="MODEL_INTERPRETATION"))
        out.append(_claim("S08.1", (
            "备选维度上，不新增套保在权利金支出与操作复杂度上占优，期货模式在零权利金与流动性上占优；"
            "主推结构则在成本边界可预期与有利方向保留之间取得平衡。"
        ), claim_type="MODEL_INTERPRETATION"))
    if facts.is_compare_only:
        conclusion = "结论止于评估：本轮仅作方案比较，尚未指定主推方案，参考方案与对照方案各有占优维度。"
    elif facts.is_baseline:
        if multi and not alt_pre:
            conclusion = f"结论止于评估：本轮仅不新增套保（基准）可行，未新增合约腿，限制来自{limit_text}。"
        else:
            conclusion = "结论止于评估：不新增套保作为比较基准，保留全部价格波动但不设锁定边界。"
    elif x.get("dominated") and x.get("stronger_count", 0) > 0 and _has(x, "stronger_candidates"):
        owner = subject if x.get("is_model_primary") else "模型首选方案"
        conclusion = (
            f"结论止于评估：{owner}并非在所有维度占优，输入记录显示另有{_ph('stronger_candidates')}可行方案"
            "在最差经营贡献、权利金与资金峰值上均不劣且至少一项更优，需复核期限、覆盖与合约条款能否解释取舍，"
            f"不宜直接认定{owner}更优。"
        )
    elif ac:
        conclusion = (
            f"结论止于评估：对照结果显示{subject}与{compare_role}在覆盖、最差经营贡献、权利金与资金峰值上各有取舍，"
            f"是否采用{subject}需结合企业期限、预算与合同安排判断。"
        )
    else:
        conclusion = "结论止于评估：各项指标需结合企业期限、预算与合同安排判断。"
    if x.get("selection_kind") == "manual" and x.get("primary_label"):
        conclusion = f"当前展示为人工指定方案，模型首选为{x['primary_label']}；" + conclusion
    out.extend([
        _claim("S08.2", (
            conclusion
            + "是否实施、实施规模与时点由企业结合预算、授信与合同安排自行决策"
            "［待人工］；本报告不构成任何投资或交易建议。"
        ), claim_type="MODEL_INTERPRETATION"),
        _claim("S08.2", (
            "实施前需确认三项前提：合同定价条款与套保期限匹配、权利金与保证金预算可用、"
            "交易对手与授信条件允许成交；任一前提变化时应重新测算。"
        ), claim_type="MODEL_INTERPRETATION"),
    ])
    return out


def disclaimer_claim() -> dict:
    """免责声明固定模板（整段引用，禁止模型生成或改写）。"""
    return {
        "section_id": "S01",
        "section": "S01.2",
        "claim_text": DISCLAIMER_TEXT,
        "anchor_refs": [],
        "claim_type": "DISCLAIMER",
        "criticality": "BLOCKING",
        "role": "note",
    }


_SECTION_ANCHOR_CANDIDATES = {
    "S01": ("net_premium", "monthly_management_cost", "worst_saving_vs_baseline"),
    "S02": ("effective_cost_upper", "basis", "implied_volatility"),
    "S03": ("spot_price", "futures_price", "implied_volatility"),
    "S04": ("net_premium", "effective_cost_upper", "worst_contribution", "price_high"),
    "S05": ("net_premium", "monthly_management_cost", "collar_net_premium"),
    "S06": ("unit_net_cost", "net_premium", "monthly_management_cost"),
    "S07": ("hedge_ratio", "basis", "unit_cost_plan_1"),
    "S08": ("worst_contribution", "liquidity_peak", "net_premium", "pessimistic_hedged"),
}


def _fill_anchors(claims: list[dict], view: LogicalView) -> None:
    """定性主张若未引数值，绑定同章可解析的支撑锚点（与详细版导语同构）。"""
    from ..lite_metrics import build_lite_numeric

    fields = build_lite_numeric(view)
    for claim in claims:
        if claim.get("claim_type") == "DISCLAIMER" or claim.get("anchor_refs"):
            continue
        candidates = _SECTION_ANCHOR_CANDIDATES.get(claim.get("section_id", ""), ())
        refs = [f"{LITE_RUN_ID}.{key}" for key in candidates if key in fields][:2]
        claim["anchor_refs"] = refs


def claims(view: LogicalView, report_type: str | None = None) -> list[dict]:
    """生成精炼版八章确定性主张（含唯一免责声明）。"""
    x = _info(view)
    result: list[dict] = []
    for builder in (_s01, _s02, _s03, _s04, _s05, _s06, _s07, _s08):
        result.extend(builder(x))
    result.append(disclaimer_claim())
    _fill_anchors(result, view)
    return result


def titles() -> dict[str, str]:
    return dict(LITE_CHAPTER_TITLES)


def validate(view: LogicalView) -> None:
    """精炼版必需字段检查：缺失时尽早失败，避免出稿后才在占位符阶段暴露。"""
    from ..render.placeholders import PlaceholderResolver

    resolver = PlaceholderResolver(view)
    if LITE_RUN_ID not in resolver.mr:
        raise ValueError("精炼版指标层未生成（LITE-001 缺失）")
    required = ("monthly_exposure", "net_premium", "funding_cost", "monthly_management_cost",
                "effective_cost_lower", "effective_cost_upper", "price_high", "price_low",
                "price_level_1", "unit_cost_plan_1", "unit_cost_unhedged_1")
    missing = [k for k in required if k not in resolver.mr[LITE_RUN_ID]]
    if missing:
        raise ValueError("精炼版指标缺失：" + "、".join(missing))
