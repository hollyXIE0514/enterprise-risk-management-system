"""精炼版（report-template-lite.md v0.2）确定性指标层。

上游两个 agent 提供的数据包不变；本模块只从 LogicalView 已有的数值字段
派生精炼版模板要求的原指标（月采购敞口、净权利金、月度管理成本、
有效成本带、全价格区间单位有效采购成本等），并以合成运行号 ``LITE-001``
注入占位符解析器，确保所有展示数值仍走五命名空间治理链路。

原则：
- 不重算定价；只做签符号汇总、比例、区间与结构到期的确定性换算；
- 每一个派生值都记录来源字段（source_ref）与时点；
- 数据包未提供的参数（如资金成本利率）按零计，并在 assumption_note 中标注。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .contracts.logical import DirectionCode, LogicalView, ValueWithMeta
from .lite_decision import (
    extract_pricing_disclosure,
    extract_recommendation,
    normalize_dynamic_windows,
    select_alternative,
)
from .lite_facts import build_plan_facts

LITE_RUN_ID = "LITE-001"
GRID_SIZE = 5
MAX_LEGS = 3


def _d(value: Any) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _vm(
    value: Any,
    unit: str,
    display_unit: str | None = None,
    precision: int = 2,
    *,
    source_ref: str = LITE_RUN_ID,
    source_type=None,
    assumption_note: str | None = None,
    as_of: str | None = None,
) -> ValueWithMeta:
    from .contracts.logical import SourceType

    return ValueWithMeta(
        value=_d(value),
        unit=unit,
        display_unit=display_unit if display_unit is not None else unit,
        display_precision=precision,
        source_type=source_type or SourceType.CALCULATION,
        source_ref=source_ref,
        as_of=as_of,
        assumption_note=assumption_note,
    )


def _copy(vm: ValueWithMeta | None, *, ref: str | None = None) -> ValueWithMeta | None:
    if vm is None:
        return None
    return vm.model_copy(update={"source_ref": ref} if ref else None)


def _is_multi(view: LogicalView) -> bool:
    params = view.pricing_result.parameters or {}
    return bool(params.get("rows") and params.get("focus") and params.get("periods"))


def _focus_prefix(params: dict) -> str:
    rows = params.get("rows") or []
    return next((r["prefix"] for r in rows if r.get("id") == params.get("focus")), "")


def _baseline_prefix(params: dict) -> str:
    rows = params.get("rows") or []
    return next((r["prefix"] for r in rows if r.get("id") == "BASELINE"), "")


def _signed_premium(leg) -> Decimal:
    sign = Decimal(1) if str(leg.side).upper() == "BUY" else Decimal(-1)
    premium = leg.premium_per_unit.value if leg.premium_per_unit is not None else Decimal(0)
    return sign * premium


def _leg_quantity(view: LogicalView, leg) -> Decimal:
    if leg.notional is not None:
        return leg.notional.value
    nf = view.pricing_result.numeric_fields
    if "notional_quantity" in nf:
        return nf["notional_quantity"].value
    monthly = _monthly_exposure_value(view)
    return monthly or Decimal(0)


def _monthly_exposure_value(view: LogicalView) -> Decimal | None:
    nf = view.pricing_result.numeric_fields
    if "purchases" in nf:
        return nf["purchases"].value
    notional = nf.get("notional_quantity")
    for rp in view.risk_paths:
        if rp.external_purchase_quantity is not None:
            return rp.external_purchase_quantity.value
        if rp.exposure_quantity is not None and notional is None:
            return rp.exposure_quantity.value
    if notional is not None:
        ratio = view.coverage_check.coverage_ratio
        if ratio is not None and ratio.value:
            return notional.value / ratio.value
        return notional.value
    return None


def _procurement_legs(view: LogicalView) -> list:
    """选取用于“有效成本带/全价格区间”的腿。

    多期案例取采购窗口（period=far）的腿；单期案例取全部腿。
    """
    legs = list(view.contract_terms.legs)
    params = view.pricing_result.parameters or {}
    contracts = params.get("contracts") or []
    if contracts and len(contracts) == len(legs):
        far = [leg for leg, c in zip(legs, contracts) if c.get("period") == "far"]
        if far:
            return far
    return legs


def _intrinsic(option_type: str, strike: Decimal, price: Decimal) -> Decimal:
    if option_type == "CALL":
        return max(price - strike, Decimal(0))
    return max(strike - price, Decimal(0))


def _structure_unit_cost(
    legs: list,
    price: Decimal,
    net_per_unit: Decimal,
    direction: DirectionCode,
) -> Decimal:
    """给定到期价格，计算结构下单位有效成本（采购）或单位有效回款（销售）。"""
    total = Decimal(0)
    for leg in legs:
        if leg.strike is None:
            continue
        sign = Decimal(1) if str(leg.side).upper() == "BUY" else Decimal(-1)
        if leg.option_type not in ("CALL", "PUT"):
            # 期货腿：线性盯市，多头在价格上行时获得价差补偿
            total += sign * (price - leg.strike.value)
            continue
        intrinsic = _intrinsic(leg.option_type, leg.strike.value, price)
        total += sign * intrinsic
    if direction == DirectionCode.INPUT_COST:
        return price - total + net_per_unit
    return price + total - net_per_unit


def _history_stats(view: LogicalView) -> tuple[Decimal | None, Decimal | None]:
    series = [p.value for p in view.market_snapshot.price_series if p.value is not None]
    if not series:
        return None, None
    return max(series), min(series)


def _effective_band(
    view: LogicalView,
    legs: list,
    net_per_unit: Decimal,
    direction: DirectionCode,
    spot: Decimal | None,
    futures: Decimal | None,
) -> tuple[Decimal | None, Decimal | None]:
    """有效成本带（采购）或有效回款带（销售）的上下沿。

    采购：上沿 = 买入看涨执行价 + 单位净权利金；下沿 = 卖出看跌执行价 + 单位净权利金
          （无卖出看跌时按现货随行 + 单位净权利金）；无期权腿时按期货价。
    销售：下沿 = 买入看跌执行价 - 单位净权利金；上沿 = 卖出看涨执行价 - 单位净权利金
          （无卖出看涨时按现货随行 - 单位净权利金）；无期权腿时按期货价。
    """
    option_legs = [leg for leg in legs if leg.strike is not None and leg.option_type in ("CALL", "PUT")]
    if not option_legs:
        # 无期权腿（纯期货）：以期货腿加权开仓价作为锁定成本，缺失时退回期货/现货价
        futures_legs = [leg for leg in legs if leg.strike is not None]
        if futures_legs:
            total_qty = sum((_leg_quantity(view, leg) for leg in futures_legs), Decimal(0))
            if total_qty:
                weighted = sum((leg.strike.value * _leg_quantity(view, leg) for leg in futures_legs), Decimal(0))
                fixed = weighted / total_qty
            else:
                fixed = sum((leg.strike.value for leg in futures_legs), Decimal(0)) / Decimal(len(futures_legs))
        else:
            fixed = futures if futures is not None else spot
        return fixed, fixed
    if direction == DirectionCode.INPUT_COST:
        call = next((l for l in option_legs if l.option_type == "CALL" and str(l.side).upper() == "BUY"), None)
        sold_put = next((l for l in option_legs if l.option_type == "PUT" and str(l.side).upper() == "SELL"), None)
        upper = (call.strike.value if call else (futures if futures is not None else spot))
        lower = (sold_put.strike.value if sold_put else spot)
        if upper is None or lower is None:
            return None, None
        return lower + net_per_unit, upper + net_per_unit
    put = next((l for l in option_legs if l.option_type == "PUT" and str(l.side).upper() == "BUY"), None)
    sold_call = next((l for l in option_legs if l.option_type == "CALL" and str(l.side).upper() == "SELL"), None)
    lower = (put.strike.value if put else spot)
    upper = (sold_call.strike.value if sold_call else spot)
    if upper is None or lower is None:
        return None, None
    return lower - net_per_unit, upper - net_per_unit


def build_lite_numeric(view: LogicalView) -> dict[str, ValueWithMeta]:
    """从 LogicalView 派生精炼版指标（失败时返回空字典，由调用方降级）。"""
    try:
        return _build(view)
    except Exception:
        return {}


def _build(view: LogicalView) -> dict[str, ValueWithMeta]:
    nf = view.pricing_result.numeric_fields
    params = view.pricing_result.parameters or {}
    multi = _is_multi(view)
    facts = build_plan_facts(view)
    as_of = view.market_snapshot.as_of.isoformat() if view.market_snapshot.as_of else None
    out: dict[str, ValueWithMeta] = {}

    def put(name: str, vm: ValueWithMeta | None) -> None:
        if vm is not None:
            out[name] = vm

    def derived(name: str, value: Any, unit: str, display_unit: str | None = None,
                precision: int = 2, note: str | None = None) -> None:
        out[name] = _vm(value, unit, display_unit, precision, source_ref=LITE_RUN_ID,
                        assumption_note=note, as_of=as_of)

    direction = view.risk_paths[0].exposure_direction if view.risk_paths else DirectionCode.INPUT_COST
    snap = view.market_snapshot

    # ---- 基准行情 ----
    series = [p for p in snap.price_series if p.value is not None]
    effective_spot = snap.spot_price
    effective_futures = snap.futures_price
    if effective_futures is None:
        # 纯期货案例：以上游期末盯市价作为期货价，缺失时退回开仓价
        effective_futures = nf.get("end_mark") or nf.get("entry_mark")
    if effective_spot is None and series:
        # 上游未提供现货价：以历史序列末值代理，并标注假设
        last = series[-1]
        effective_spot = _vm(last.value, "元/吨", "元/吨", 2, source_ref=LITE_RUN_ID,
                             as_of=as_of, assumption_note="上游未提供现货价，以历史序列末值代理")
    if effective_spot is not None:
        put("spot_price", effective_spot)
    if effective_futures is not None:
        put("futures_price", effective_futures)
    put("implied_volatility", _copy(snap.implied_volatility, ref=snap.implied_volatility.source_ref if snap.implied_volatility else None))
    put("historical_volatility", _copy(snap.historical_volatility, ref=snap.historical_volatility.source_ref if snap.historical_volatility else None))

    spot = effective_spot.value if effective_spot is not None else None
    futures = effective_futures.value if effective_futures is not None else None
    if futures is not None and spot is not None:
        derived("basis", futures - spot, "元/吨", "元/吨", 2)
        if spot:
            ratio = (futures - spot) / spot
            out["basis_ratio"] = _vm(ratio, "ratio", "%", 2, source_ref=LITE_RUN_ID, as_of=as_of)

    high, low = _history_stats(view)
    derived("price_high", high if high is not None else "0", "元/吨", "元/吨", 2,
            note=None if high is not None else "上游未提供历史价格序列")
    derived("price_low", low if low is not None else "0", "元/吨", "元/吨", 2,
            note=None if low is not None else "上游未提供历史价格序列")
    if high is not None and low:
        out["price_amplitude"] = _vm((high - low) / low, "ratio", "%", 2, source_ref=LITE_RUN_ID, as_of=as_of)
    else:
        derived("price_amplitude", 0, "ratio", "%", 2, note="上游未提供历史价格序列")

    # ---- 月采购敞口 / 名义量 / 覆盖率 ----
    monthly = _monthly_exposure_value(view)
    if monthly is not None:
        if "purchases" in nf:
            put("monthly_exposure", _copy(nf["purchases"]))
            out["monthly_exposure"].source_ref = "CALC-MULTI.purchases"
        else:
            out["monthly_exposure"] = _vm(monthly, "吨", "吨", 0, source_ref=LITE_RUN_ID, as_of=as_of)

    if multi:
        pre = _focus_prefix(params)
        base = _baseline_prefix(params)
        for name, key in (("near_exposure", "near"), ("far_exposure", "far"),
                          ("existing_protection", "existing")):
            put(name, _copy(nf.get(key)))
        # 按实际期间键映射覆盖数量，不再把 qty0/qty1 固定解释为近/远端
        for key, vm in facts.covered_by_period.items():
            out[f"{key}_covered"] = _copy(vm)
        put("worst_contribution", _copy(nf.get(pre + "worst"), ref=f"CALC-MULTI.{pre}worst"))
        put("liquidity_peak", _copy(nf.get(pre + "peak"), ref=f"CALC-MULTI.{pre}peak"))
        put("baseline_worst", _copy(nf.get(base + "worst"), ref=f"CALC-MULTI.{base}worst"))
        put("target", _copy(nf.get("target")))
        put("total_candidates", _copy(nf.get("total")))
        put("eligible_candidates", _copy(nf.get("allowed")))
        if nf.get("premium_cap") is not None:
            put("premium_budget", _copy(nf["premium_cap"]))
        if nf.get("cap") is not None:
            put("liquidity_budget", _copy(nf["cap"]))
        if nf.get("max_cover") is not None:
            put("max_coverage", _copy(nf["max_cover"]))
        elif params.get("max_cover") is not None:
            derived("max_coverage", params["max_cover"], "ratio", "%", 2)
        # 上游换模披露的数值字段原样纳入精炼版命名空间，供复核提示引用
        for name, vm in nf.items():
            if name.startswith("pricing_") and name not in out:
                out[name] = _copy(vm, ref=f"CALC-MULTI.{name}")
        disclosure, _ = extract_pricing_disclosure(params)
        groups = disclosure.get("groups") if isinstance(disclosure, dict) else None
        if isinstance(groups, list) and groups and "pricing_groups" not in out:
            derived("pricing_groups", len(groups), "组", "组", 0)
            switched = sum(
                1 for g in groups if isinstance(g, dict)
                and (g.get("switched") is True or str(g.get("switched")).strip().lower() in {"true", "1", "yes"})
            )
            derived("pricing_switch", switched, "组", "组", 0)
        rec = extract_recommendation(params)
        if rec.get("dominated") or rec.get("ai_stronger") is not None:
            stronger = rec.get("ai_stronger") or 0
            if stronger == 0 and rec.get("dominated"):
                focus_vals = [nf.get(pre + suffix) for suffix in ("worst", "premium", "peak")]
                if all(v is not None for v in focus_vals):
                    fw, fp, fk = (v.value for v in focus_vals)
                    for row in params.get("rows") or []:
                        if row.get("id") in (params.get("focus"), "BASELINE"):
                            continue
                        other_pre = str(row.get("prefix") or "")
                        ov = [nf.get(other_pre + suffix) for suffix in ("worst", "premium", "peak")]
                        if any(v is None for v in ov):
                            continue
                        ow, op, ok = (v.value for v in ov)
                        not_worse = ow >= fw and op <= fp and ok <= fk
                        strictly_better = ow > fw or op < fp or ok < fk
                        if not_worse and strictly_better:
                            stronger += 1
            derived("stronger_candidates", stronger, "个", "个", 0,
                    note="来自上游 recommendation.dominated/ai_stronger")
        far_exp = facts.exposure_for("far")
        if far_exp is not None:
            far_cov = facts.covered_by_period.get("far")
            far_covered_qty = far_cov.value if far_cov is not None else Decimal(0)
            far_gap = max(far_exp.value - far_covered_qty, Decimal(0))
            out["far_gap"] = _vm(far_gap, "吨", "吨", 0, source_ref=LITE_RUN_ID, as_of=as_of)
            if far_cov is not None and far_exp.value:
                out["far_cover_ratio"] = _vm(far_cov.value / far_exp.value, "ratio", "%", 2,
                                             source_ref=LITE_RUN_ID, as_of=as_of)
        covered_qty = facts.covered_quantity()
        out["covered_quantity"] = _vm(covered_qty, "吨", "吨", 0, source_ref=LITE_RUN_ID, as_of=as_of)
        exposure_total = sum((vm.value for vm in facts.exposures.values()), Decimal(0))
        if exposure_total:
            out["hedge_ratio"] = _vm(covered_qty / exposure_total, "ratio", "%", 2,
                                     source_ref=LITE_RUN_ID, as_of=as_of)
        net_premium_vm = _copy(nf.get(pre + "premium"), ref=f"CALC-MULTI.{pre}premium")
    else:
        notional = nf.get("notional_quantity")
        if notional is not None:
            out["covered_quantity"] = _vm(notional.value, "吨", "吨", 0, source_ref=LITE_RUN_ID, as_of=as_of)
        cov = view.coverage_check.coverage_ratio
        if cov is not None:
            put("hedge_ratio", _copy(cov, ref="CHK-002.coverage_ratio"))
        net_premium_vm = _copy(nf.get("premium_total"), ref="CALC-001.premium_total")
        if net_premium_vm is None and view.contract_terms.legs:
            total = Decimal(0)
            for leg in view.contract_terms.legs:
                total += _signed_premium(leg) * _leg_quantity(view, leg)
            net_premium_vm = _vm(total, "元", "万元", 2, source_ref=LITE_RUN_ID, as_of=as_of)
        if net_premium_vm is None:
            net_premium_vm = _vm(0, "元", "万元", 2, source_ref=LITE_RUN_ID, as_of=as_of,
                                 assumption_note="上游未提供净权利金字段，按零计")

    # ---- 净权利金 / 资金成本 / 月度管理成本 ----
    net_premium = net_premium_vm.value if net_premium_vm is not None else Decimal(0)
    put("net_premium", net_premium_vm)
    r_raw = params.get("r")
    t_raw = params.get("T")
    if t_raw is None and nf.get("T") is not None:
        t_raw = str(nf["T"].value)
    funding_note = None
    funding = Decimal(0)
    if r_raw is not None and t_raw is not None:
        try:
            funding = net_premium * _d(r_raw) * _d(t_raw)
        except Exception:
            funding = Decimal(0)
            funding_note = "资金成本参数不可解析，按零计"
    else:
        funding_note = "上游未提供资金成本利率参数，资金成本按零计"
    out["funding_cost"] = _vm(funding, "元", "万元", 2, source_ref=LITE_RUN_ID,
                              assumption_note=funding_note, as_of=as_of)
    management = net_premium + funding
    out["monthly_management_cost"] = _vm(management, "元", "万元", 2, source_ref=LITE_RUN_ID,
                                         assumption_note=funding_note, as_of=as_of)
    if monthly:
        out["per_unit_management_cost"] = _vm(management / monthly, "元/吨", "元/吨", 2,
                                              source_ref=LITE_RUN_ID, as_of=as_of)

    # ---- 结构腿：单位净权利金、有效成本带 ----
    legs = _procurement_legs(view)
    if facts.multi and facts.parts:
        part_periods = {part.period_key for part in facts.parts}
        preferred = [leg for leg in view.contract_terms.legs
                     if any((c.get("period") in part_periods)
                            for c in (params.get("contracts") or [])[:len(view.contract_terms.legs)]
                            if c is not None)]
        # contracts 与 legs 等长时才可按期间过滤；否则保留全部实际展示腿
        contracts = params.get("contracts") or []
        if len(contracts) == len(view.contract_terms.legs):
            far = [leg for leg, c in zip(view.contract_terms.legs, contracts)
                   if c.get("period") == "far" and "far" in part_periods]
            legs = far or list(view.contract_terms.legs)
        elif preferred:
            legs = preferred
    unit_net = Decimal(0)
    for leg in legs:
        unit_net += _signed_premium(leg)
    out["unit_net_cost"] = _vm(unit_net, "元/吨", "元/吨", 2, source_ref=LITE_RUN_ID, as_of=as_of)
    if facts.is_baseline:
        base_price = spot if spot is not None else futures
        lower, upper = base_price, base_price
    else:
        lower, upper = _effective_band(view, legs, unit_net, direction, spot, futures)
    if lower is not None and upper is not None:
        out["effective_cost_lower"] = _vm(lower, "元/吨", "元/吨", 2, source_ref=LITE_RUN_ID, as_of=as_of)
        out["effective_cost_upper"] = _vm(upper, "元/吨", "元/吨", 2, source_ref=LITE_RUN_ID, as_of=as_of)
    else:
        out["effective_cost_lower"] = _vm(0, "元/吨", "元/吨", 2, source_ref=LITE_RUN_ID,
                                          assumption_note="上游缺少执行价或现货价，无法计算下沿", as_of=as_of)
        out["effective_cost_upper"] = _vm(0, "元/吨", "元/吨", 2, source_ref=LITE_RUN_ID,
                                          assumption_note="上游缺少执行价或现货价，无法计算上沿", as_of=as_of)

    # ---- 期货对照行（结构成本对比表第二行）----
    if futures is not None:
        out["futures_net_premium"] = _vm(0, "元", "万元", 2, source_ref=LITE_RUN_ID,
                                          assumption_note="期货无期权权利金", as_of=as_of)
        out["futures_management_cost"] = _vm(0, "元", "万元", 2, source_ref=LITE_RUN_ID,
                                              assumption_note="期货无期权权利金；保证金资金成本未计", as_of=as_of)
        out["futures_band_lower"] = _vm(futures, "元/吨", "元/吨", 2, source_ref=LITE_RUN_ID, as_of=as_of)
        out["futures_band_upper"] = _vm(futures, "元/吨", "元/吨", 2, source_ref=LITE_RUN_ID, as_of=as_of)

    # ---- 逐腿报价字段（最多 3 腿）----
    all_legs = list(view.contract_terms.legs)
    for idx, leg in enumerate(all_legs[:MAX_LEGS], start=1):
        if leg.strike is not None:
            out[f"leg_{idx}_strike"] = _vm(leg.strike.value, "元/吨", "元/吨", 2, source_ref=LITE_RUN_ID, as_of=as_of)
        out[f"leg_{idx}_premium"] = _vm(_signed_premium(leg), "元/吨", "元/吨", 2,
                                        source_ref=LITE_RUN_ID, as_of=as_of)
        out[f"leg_{idx}_qty"] = _vm(_leg_quantity(view, leg), "吨", "吨", 0,
                                    source_ref=LITE_RUN_ID, as_of=as_of)

    # ---- 结构成本拆分（买权支出 / 卖权收入 / 领口净权利金）----
    call_cost = Decimal(0)
    put_cost = Decimal(0)
    put_income = Decimal(0)
    call_income = Decimal(0)
    for leg in all_legs:
        amount = abs(_signed_premium(leg)) * _leg_quantity(view, leg)
        side = str(leg.side).upper()
        if leg.option_type == "CALL" and side == "BUY":
            call_cost += amount
        elif leg.option_type == "PUT" and side == "BUY":
            put_cost += amount
        elif leg.option_type == "PUT" and side == "SELL":
            put_income += amount
        elif leg.option_type == "CALL" and side == "SELL":
            call_income += amount
    out["call_cost_total"] = _vm(call_cost, "元", "万元", 2, source_ref=LITE_RUN_ID, as_of=as_of)
    out["put_cost_total"] = _vm(put_cost, "元", "万元", 2, source_ref=LITE_RUN_ID, as_of=as_of)
    out["put_income_total"] = _vm(put_income, "元", "万元", 2, source_ref=LITE_RUN_ID, as_of=as_of)
    out["call_income_total"] = _vm(call_income, "元", "万元", 2, source_ref=LITE_RUN_ID, as_of=as_of)
    out["buy_premium_total"] = _vm(call_cost + put_cost, "元", "万元", 2, source_ref=LITE_RUN_ID, as_of=as_of)
    out["sell_premium_total"] = _vm(put_income + call_income, "元", "万元", 2, source_ref=LITE_RUN_ID, as_of=as_of)
    collar_call = Decimal(0)
    collar_income = Decimal(0)
    collar_qty = Decimal(0)
    for leg in legs:
        amount = abs(_signed_premium(leg)) * _leg_quantity(view, leg)
        side = str(leg.side).upper()
        if leg.option_type == "CALL" and side == "BUY":
            collar_call += amount
            collar_qty = max(collar_qty, _leg_quantity(view, leg))
        elif leg.option_type == "PUT" and side == "SELL":
            collar_income += amount
            collar_qty = max(collar_qty, _leg_quantity(view, leg))
    collar_net = collar_call - collar_income
    if not multi:
        # 单期案例：领口口径即全结构口径（含单腿看跌/看涨与期货）
        collar_call = call_cost
        collar_income = put_income
        collar_net = net_premium
        collar_qty = out.get("covered_quantity").value if out.get("covered_quantity") is not None else collar_qty
    out["collar_call_cost"] = _vm(collar_call, "元", "万元", 2, source_ref=LITE_RUN_ID, as_of=as_of)
    out["collar_put_income"] = _vm(collar_income, "元", "万元", 2, source_ref=LITE_RUN_ID, as_of=as_of)
    out["collar_net_premium"] = _vm(collar_net, "元", "万元", 2, source_ref=LITE_RUN_ID, as_of=as_of)
    out["collar_quantity"] = _vm(collar_qty, "吨", "吨", 0, source_ref=LITE_RUN_ID, as_of=as_of)
    # 领口口径的权利金资金成本：复用同一利率与期限参数（缺失按零并在 assumption_note 标注）
    collar_funding = Decimal(0)
    if r_raw is not None and t_raw is not None:
        try:
            collar_funding = collar_net * _d(r_raw) * _d(t_raw)
        except Exception:
            collar_funding = Decimal(0)
    out["collar_management_cost"] = _vm(collar_net + collar_funding, "元", "万元", 2,
                                        source_ref=LITE_RUN_ID, assumption_note=funding_note, as_of=as_of)
    if not multi:
        out["collar_management_cost"] = out["monthly_management_cost"]

    # ---- 期限（月）：用于将节省额折算月成本 ----
    horizon = next((rp.hedge_horizon_months for rp in view.risk_paths if rp.hedge_horizon_months), None)
    horizon_dec = Decimal(horizon) if horizon else Decimal(1)
    out["horizon_months"] = _vm(horizon_dec, "月", "月", 0, source_ref=LITE_RUN_ID,
                                assumption_note=None if horizon else "上游未提供期限，按一个月折算", as_of=as_of)

    # ---- 三层节省：相对基准 / 期货 / 最接近备选的最差经营贡献改善 ----
    if multi:
        focus_row = next(r for r in params["rows"] if r["id"] == params["focus"])
        base_pre = _baseline_prefix(params)
        focus_worst = nf.get(pre + "worst")
        if focus_worst is not None:
            others = [r for r in params["rows"] if r["id"] not in (params["focus"], "BASELINE")]
            futures_row = next((r for r in others if "期货" in str(r.get("label", ""))), None)
            alt_row, _ = select_alternative(params, nf, str(params.get("focus")), params["rows"])
            for key, other_pre in (("baseline", base_pre),
                                   ("futures", futures_row["prefix"] if futures_row else None),
                                   ("alternative", alt_row.get("prefix") if alt_row else None)):
                if not other_pre or nf.get(other_pre + "worst") is None:
                    continue
                if key == "baseline" and params.get("focus") == "BASELINE":
                    continue
                saving = focus_worst.value - nf[other_pre + "worst"].value
                out[f"worst_saving_vs_{key}"] = _vm(saving, "元", "万元", 2, source_ref=LITE_RUN_ID, as_of=as_of)
                out[f"worst_saving_vs_{key}_monthly"] = _vm(saving / horizon_dec, "元", "万元", 2,
                                                            source_ref=LITE_RUN_ID, as_of=as_of)
    else:
        for idx, sc in enumerate(view.scenarios[:3], start=1):
            f = sc.numeric_fields
            if "cost_saving" in f:
                saving = f["cost_saving"].value
                out[f"scenario_saving_{idx}"] = _vm(saving, "元", "万元", 2,
                                                    source_ref=f"{sc.run_id}.cost_saving", as_of=as_of)
                out[f"scenario_saving_{idx}_monthly"] = _vm(saving / horizon_dec, "元", "万元", 2,
                                                            source_ref=LITE_RUN_ID, as_of=as_of)

    # ---- 全价格区间（5 档）----
    # 区间覆盖历史高低点与结构执行价，并向两端各留 5% 缓冲，保证行权边界可见。
    strikes = [leg.strike.value for leg in view.contract_terms.legs if leg.strike is not None]
    grid_high = high
    grid_low = low
    if strikes:
        grid_high = max(grid_high, max(strikes)) if grid_high is not None else max(strikes)
        grid_low = min(grid_low, min(strikes)) if grid_low is not None else min(strikes)
    if grid_high is None or grid_low is None or grid_high <= grid_low or grid_high <= 0:
        if spot is not None:
            grid_high = spot * Decimal("1.2")
            grid_low = spot * Decimal("0.8")
        else:
            grid_high = Decimal(0)
            grid_low = Decimal(0)
    grid_high = grid_high * Decimal("1.05")
    grid_low = grid_low * Decimal("0.95")
    levels: list[Decimal] = []
    if grid_high > grid_low:
        step = (grid_high - grid_low) / Decimal(GRID_SIZE - 1)
        levels = [grid_low + step * i for i in range(GRID_SIZE)]
    else:
        levels = [grid_low for _ in range(GRID_SIZE)]
    for i, price in enumerate(levels, start=1):
        out[f"price_level_{i}"] = _vm(price, "元/吨", "元/吨", 2, source_ref=LITE_RUN_ID, as_of=as_of)
        out[f"unit_cost_unhedged_{i}"] = _vm(price, "元/吨", "元/吨", 2, source_ref=LITE_RUN_ID, as_of=as_of)
        plan_cost = _structure_unit_cost(legs, price, unit_net, direction) if legs else (
            futures if futures is not None else price)
        out[f"unit_cost_plan_{i}"] = _vm(plan_cost, "元/吨", "元/吨", 2, source_ref=LITE_RUN_ID, as_of=as_of)
        futures_cost = futures if futures is not None else price
        out[f"unit_cost_futures_{i}"] = _vm(futures_cost, "元/吨", "元/吨", 2, source_ref=LITE_RUN_ID, as_of=as_of)
        improvement = (price - plan_cost) if direction == DirectionCode.INPUT_COST else (plan_cost - price)
        out[f"unit_improvement_{i}"] = _vm(improvement, "元/吨", "元/吨", 2, source_ref=LITE_RUN_ID, as_of=as_of)

    # ---- 动态窗口：当前敏感量 / 未来剩余敞口（与名义覆盖量分开标注）----
    for window in normalize_dynamic_windows(params):
        key = window["key"]
        if window.get("current") is not None:
            out[f"{key}_current_sensitivity"] = _vm(
                window["current"], "吨", "吨", 2, source_ref=LITE_RUN_ID, as_of=as_of,
                assumption_note="当前净敏感量，与名义覆盖量口径不同")
        if window.get("future") is not None:
            out[f"{key}_future_exposure"] = _vm(
                window["future"], "吨", "吨", 2, source_ref=LITE_RUN_ID, as_of=as_of,
                assumption_note="价格与隐含波动率不变、未提前行权且首次观察完成假设下的未来剩余敞口")

    # ---- 情景层面：悲观情景对冲前后 ----
    pess = next((sc for sc in view.scenarios
                 if str(sc.scenario_type or "").upper() == "PESSIMISTIC"
                 or "PESSIMISTIC" in str(sc.run_id or "").upper()), None)
    if pess is None:
        pess = next((sc for sc in view.scenarios if "cost_saving" in sc.numeric_fields), None)
    if pess is not None:
        f = pess.numeric_fields
        if "hedged_cashflow" in f and "unhedged_cashflow" in f:
            out["pessimistic_unhedged"] = _copy(f["unhedged_cashflow"], ref=f"{pess.run_id}.unhedged_cashflow")
            out["pessimistic_hedged"] = _copy(f["hedged_cashflow"], ref=f"{pess.run_id}.hedged_cashflow")
        if "cost_saving" in f:
            out["pessimistic_saving"] = _copy(f["cost_saving"], ref=f"{pess.run_id}.cost_saving")

    return out
