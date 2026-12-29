"""上游 v3.0 物理包 → 逻辑视图适配器。

独占字段映射（v4.0 §2.4）：节点代码只认 LogicalView，不感知 v3.0 物理字段链。
本文件是 v3.0 与逻辑视图之间唯一允许出现物理字段名的地方。

方向映射 / 版本协商 / source_type 均在此收敛，D 正式契约到位后只改本文件。
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from ..contracts.logical import (
    BundleMeta,
    CaseRecord,
    ClauseRiskMatch,
    CompanyFact,
    CompanyProfile,
    ContractLeg,
    ContractTerms,
    CoverageCheck,
    DataGap,
    DemandNeed,
    DemandProfile,
    DesignRationale,
    DirectionCheck,
    DirectionCode,
    EvidenceIndex,
    EvidenceItem,
    FactorLayer,
    GapCode,
    LogicalView,
    MarketSnapshot,
    PricePoint,
    PricingResult,
    RiskFactor,
    RiskPath,
    Scenario,
    Severity,
    SourceType,
    Transferability,
    ValueWithMeta,
)

# 敞口方向 → 逻辑 direction_code（v4.0 §2.4；INVENTORY_DOWN 归 OUTPUT_REVENUE 为 T2 provisional）
_DIRECTION_MAP = {
    "COST_UP": DirectionCode.INPUT_COST,
    "COST_DOWN": DirectionCode.INPUT_COST,
    "REVENUE_UP": DirectionCode.OUTPUT_REVENUE,
    "REVENUE_DOWN": DirectionCode.OUTPUT_REVENUE,
    "INVENTORY_DOWN": DirectionCode.OUTPUT_REVENUE,
}

_GAP_SEVERITY_MAP = {
    "BLOCKER": Severity.BLOCKING,
    "WARNING": Severity.REMOVABLE,  # 过渡期：WARNING 不阻断
    "INFO": Severity.REMOVABLE,
}


class ContractViolationError(ValueError):
    """版本协商失败 / 结构不可解析。"""


def _decimal(value: Any) -> Optional[Decimal]:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _vm(obj: Optional[dict]) -> Optional[ValueWithMeta]:
    """把 v3.0 数值对象解析为 ValueWithMeta（五项治理字段保留）。"""
    if not obj or "value" not in obj:
        return None
    value = _decimal(obj["value"])
    # Decimal("0.00") carries source precision even though it is falsey.
    return ValueWithMeta(
        value=value if value is not None else Decimal("0"),
        unit=obj.get("unit", ""),
        display_unit=obj.get("display_unit", obj.get("unit", "")),
        display_precision=int(obj.get("display_precision", 2)),
        source_type=SourceType(obj.get("source_type", "PUBLIC_SOURCE")),
        source_ref=obj.get("source_ref", ""),
        as_of=obj.get("as_of"),
        assumption_note=obj.get("assumption_note"),
    )


def _direction(raw: Optional[str]) -> DirectionCode:
    if raw not in _DIRECTION_MAP:
        # 未知方向 → 保守归为 INPUT_COST 并在调用方校验（V37 会拦）
        return DirectionCode.INPUT_COST
    return _DIRECTION_MAP[raw]


def _gap(raw: Optional[str]) -> GapCode:
    try:
        return GapCode(raw)
    except ValueError:
        return GapCode.DATA_GAP


def _profile(profile: dict) -> CompanyProfile:
    financial: dict[str, ValueWithMeta] = {}
    for key in ("core_cost_ratio", "customer_concentration"):
        vm = _vm(profile.get(key))
        if vm is not None:
            financial[key] = vm
    return CompanyProfile(
        company_id=profile.get("company_id", ""),
        company_name=profile.get("company_name", ""),
        name_short=profile.get("name_short"),
        industry=profile.get("industry"),
        scale_tier=profile.get("scale_level"),
        listing_code=profile.get("company_code"),
        region=profile.get("region"),
        sub_industry=profile.get("sub_industry"),
        chain_position=profile.get("chain_position"),
        main_product=profile.get("main_product"),
        key_raw_material=profile.get("key_raw_material"),
        major_customers=profile.get("major_customers"),
        capacity_note=profile.get("capacity_note"),
        financial_features=financial,
        profile_narrative=str(profile.get("profile_narrative", "")) or None,
    )


def _facts(facts: list) -> list[CompanyFact]:
    out: list[CompanyFact] = []
    for f in facts:
        out.append(
            CompanyFact(
                fact_id=f.get("fact_id", ""),
                field=f.get("metric", ""),
                value=_vm(f),  # type: ignore[arg-type]
                period=f.get("period"),
            )
        )
    return out


def _risk_paths(paths: list) -> list[RiskPath]:
    out: list[RiskPath] = []
    for p in paths:
        factors = [
            RiskFactor(
                name=f.get("name", ""),
                layer=FactorLayer(f.get("layer", "COMPANY")),
                mechanism=f.get("mechanism"),
                evidence_ref=f.get("evidence_ref"),
            )
            for f in p.get("factors", [])
        ]
        out.append(
            RiskPath(
                path_id=p.get("path_id", ""),
                exposure_direction=_direction(p.get("exposure_direction")),
                factors=factors,
                exposure_quantity=_vm(p.get("exposure_quantity")),
                external_purchase_quantity=_vm(p.get("external_purchase_quantity")),
                hedge_quantity=_vm(p.get("hedge_quantity")),
                hedge_horizon_months=p.get("hedge_horizon_months"),
                coverage_period_months=p.get("coverage_period_months"),
                locked_quantity=_vm(p.get("locked_quantity")),
                open_quantity=_vm(p.get("open_quantity")),
                hedge_existing=_vm(p.get("hedge_existing")),
                inventory_quantity=_vm(p.get("inventory_quantity")),
                quant_features={
                    q.get("metric", ""): _vm(q.get("numeric"))
                    for q in p.get("quant_features", [])
                },
            )
        )
    return out


def _cases(cases: list) -> list[CaseRecord]:
    out: list[CaseRecord] = []
    for c in cases:
        out.append(
            CaseRecord(
                case_id=c.get("case_id", ""),
                event_name=c.get("event_name"),
                industry=c.get("industry"),
                risk_type=c.get("risk_type"),
                applicable_risk_types=c.get("applicable_risk_types", []),
                shock_magnitude=_vm(c.get("shock_magnitude")),
                shock_direction=c.get("shock_direction"),
                outcome=c.get("result_summary"),
                evidence_ref=c.get("evidence_ref"),
            )
        )
    return out


def _transferability(items: list) -> list[Transferability]:
    out: list[Transferability] = []
    for t in items:
        out.append(
            Transferability(
                case_id=t.get("case_id", ""),
                level=t.get("transferability_level"),
                similarities=[s.get("text", "") for s in t.get("similarities", [])],
                differences=[s.get("text", "") for s in t.get("differences", [])],
                non_transferable=[s.get("text", "") for s in t.get("non_transferable", [])],
            )
        )
    return out


def _evidence(registry: list) -> EvidenceIndex:
    items = [
        EvidenceItem(
            ref_id=e.get("evidence_id", ""),
            title=e.get("title"),
            publisher=e.get("publisher"),
            published_at=e.get("published_at"),
            excerpt=e.get("excerpt"),
        )
        for e in registry
    ]
    # 简化：全部归 company_refs；宏观/产业分列由 factors[].layer 在 N1 处理
    return EvidenceIndex(company_refs=items, context_refs=[])


def _demand(profile: dict) -> DemandProfile:
    return DemandProfile(
        needs=[
            DemandNeed(
                layer=n.get("layer"),
                need_statement=n.get("need_statement", ""),
                priority=n.get("priority"),
                linked_risk_ids=n.get("linked_risk_ids", []),
            )
            for n in profile.get("needs", [])
        ]
    )


def _contract(instrument: dict) -> ContractTerms:
    legs = [
        ContractLeg(
            side=l.get("side"),
            option_type=l.get("option_type"),
            exercise_style=l.get("exercise_style", instrument.get("exercise_style")),
            settlement_type=l.get("settlement_type", instrument.get("settlement_type")),
            strike=_vm(l.get("strike_price")),
            premium_per_unit=_vm(l.get("premium_per_unit")),
            notional=_vm(l.get("notional_quantity")),
            greeks={
                g: _vm(l.get(g))  # type: ignore[arg-type]
                for g in ("delta", "gamma", "vega", "theta", "rho")
                if l.get(g)
            },
        )
        for l in instrument.get("legs", [])
    ]
    return ContractTerms(
        instrument_id=instrument.get("instrument_id", ""),
        underlying=instrument.get("underlying"),
        instrument_type=instrument.get("instrument_type"),
        exercise_style=instrument.get("exercise_style"),
        settlement_type=instrument.get("settlement_type"),
        notional_quantity=_vm(instrument.get("notional_quantity")),
        payoff_direction=instrument.get("payoff_direction"),
        expiration_date=instrument.get("expiration_date"),
        tenor_years=_vm(instrument.get("tenor_years")),
        legs=legs,
    )


def _snapshot(snap: dict) -> MarketSnapshot:
    series = [
        PricePoint(as_of=p.get("date", ""), value=_decimal(p.get("close", {}).get("value")) or Decimal("0"))
        for p in snap.get("price_series", [])
    ]
    stats: dict[str, ValueWithMeta] = {}
    for k in ("high_price", "low_price", "current_price", "amplitude", "max_gain_pct", "max_drawdown_pct"):
        vm = _vm(snap.get(k))
        if vm is not None:
            stats[k] = vm
    return MarketSnapshot(
        snapshot_id=snap.get("snapshot_id", ""),
        as_of=_parse_date(snap.get("as_of")),
        price_series=series,
        price_stats=stats,
        implied_volatility=_vm(snap.get("implied_volatility")),
        spot_price=_vm(snap.get("spot_price")),
        futures_price=_vm(snap.get("futures_price")),
        historical_volatility=_vm(snap.get("historical_volatility")),
    )


def _parse_date(raw: Optional[str]):
    from datetime import date

    if not raw:
        return date.today()
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return date.today()


#: 新版交接包可能在参数或运行记录顶层携带的决策/披露字段，统一透传到 pricing.parameters
_PASSTHROUGH_KEYS = ("recommendation", "decision", "decision_view", "pricing_disclosure",
                     "pricing_check", "dynamic_windows", "exposure_windows")


def _split_model_runs(runs: list) -> tuple[PricingResult, list[Scenario], DirectionCheck, CoverageCheck]:
    pricing = PricingResult(run_id="", market_as_of=_parse_date(None))
    scenarios: list[Scenario] = []
    direction = DirectionCheck(run_id="", direction_code=DirectionCode.INPUT_COST)
    coverage = CoverageCheck(run_id="")
    for r in runs:
        rt = r.get("run_type", "")
        rid = r.get("run_id", "")
        nf = {k: _vm(v) for k, v in r.get("numeric_fields", {}).items() if isinstance(v, dict)}
        if rt == "PRICING" or rid.startswith("CALC-"):
            params = dict(r.get("parameters", {}))
            for key in _PASSTHROUGH_KEYS:
                if key in r and key not in params:
                    params[key] = r[key]
            pricing = PricingResult(
                run_id=rid,
                market_as_of=_parse_date(r.get("market_as_of") or None),
                numeric_fields=nf,
                parameters=params,
            )
        elif rt == "SCENARIO" or rid.startswith("SCN-"):
            scenarios.append(
                Scenario(
                    run_id=rid,
                    scenario_status=r.get("scenario_status", "COMPUTABLE"),
                    scenario_type=r.get("scenario_type"),
                    conditional_label=r.get("conditional_label"),
                    numeric_fields=nf,
                )
            )
        elif rt == "CHECK" or rid.startswith("CHK-"):
            ctype = r.get("check_type", "")
            if ctype == "DIRECTION" or r.get("check_id", "").startswith("CHK-"):
                # 按 check_type 分流
                if ctype == "DIRECTION":
                    direction = DirectionCheck(
                        run_id=rid,
                        direction_code=_direction(r.get("conclusion", "") or ""),
                        payoff_direction=None,
                        checks={"is_aligned": r.get("is_aligned")},
                    )
                elif ctype == "COVERAGE":
                    coverage = CoverageCheck(
                        run_id=rid,
                        coverage_ratio=_vm(r.get("coverage_ratio")),
                        uncovered_quantity=_vm(r.get("uncovered_quantity")),
                    )
    return pricing, scenarios, direction, coverage


def _design(dr: dict) -> DesignRationale:
    matches = [
        ClauseRiskMatch(
            risk_id=m.get("risk_id", ""),
            clause_field=m.get("clause_field", ""),
            match_strength=m.get("match_strength"),
            rationale=m.get("rationale"),
        )
        for m in dr.get("clause_risk_mapping", [])
    ]
    return DesignRationale(
        clause_risk_mapping={m.risk_id: m.clause_field for m in matches},
        clause_risk_matches=matches,
        failure_modes=[f.get("trigger", "") for f in dr.get("failure_modes", [])],
        narrative=dr.get("design_principle"),
    )


def _data_gaps(gaps: list) -> list[DataGap]:
    out: list[DataGap] = []
    for g in gaps:
        out.append(
            DataGap(
                gap_code=_gap(g.get("gap_code")),
                severity=_GAP_SEVERITY_MAP.get(g.get("severity"), Severity.REMOVABLE),
                affected_sections=g.get("affected_sections", []),
                owner=g.get("owner", "外部许可"),
                note=g.get("description"),
            )
        )
    return out


def build_logical_view(case_bundle: dict, derivative_bundle: dict) -> LogicalView:
    """两个 v3.0 物理包 → 逻辑视图（N0 调用）。"""
    cmeta = case_bundle.get("meta", {})
    dmeta = derivative_bundle.get("meta", {})

    # 版本协商：未知版本 → CONTRACT_VIOLATION
    if cmeta.get("schema_version") != "3.0" or dmeta.get("schema_version") != "3.0":
        raise ContractViolationError(
            f"schema_version 不支持：case={cmeta.get('schema_version')} deriv={dmeta.get('schema_version')}"
        )

    pricing, scenarios, direction, coverage = _split_model_runs(
        derivative_bundle.get("model_runs", [])
    )
    for key in _PASSTHROUGH_KEYS:
        if key in derivative_bundle and key not in pricing.parameters:
            pricing.parameters[key] = derivative_bundle[key]

    return LogicalView(
        meta=BundleMeta(
            schema_version="v1",
            bundle_id=dmeta.get("bundle_id", cmeta.get("bundle_id", "")),
            task_id=cmeta.get("task_id", ""),
            company_id=cmeta.get("company_id", ""),
            is_current=True,
            source_case_bundle_id=dmeta.get("source_case_bundle_id"),
        ),
        case_bundle_id=cmeta.get("bundle_id", ""),
        derivative_bundle_id=dmeta.get("bundle_id", ""),
        company_profile=_profile(case_bundle.get("profile", {})),
        company_facts=_facts(case_bundle.get("facts", [])),
        risk_paths=_risk_paths(case_bundle.get("risk_paths", [])),
        case_records=_cases(case_bundle.get("top_cases", [])),
        transferability=_transferability(case_bundle.get("transferability", [])),
        evidence_index=_evidence(case_bundle.get("evidence_registry", [])),
        demand_profile=_demand(case_bundle.get("demand_profile", {})),
        contract_terms=_contract(derivative_bundle.get("instrument", {})),
        market_snapshot=_snapshot(derivative_bundle.get("market_snapshot", {})),
        pricing_result=pricing,
        scenarios=scenarios,
        direction_check=direction,
        coverage_check=coverage,
        design_rationale=_design(derivative_bundle.get("design_rationale", {})),
        assumptions=[a.get("statement", "") for a in derivative_bundle.get("assumptions", [])],
        data_gaps=_data_gaps(case_bundle.get("data_gaps", []))
        + _data_gaps(derivative_bundle.get("data_gaps", [])),
    )
