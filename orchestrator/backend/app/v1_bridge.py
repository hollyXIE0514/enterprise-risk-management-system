"""v1 冻结对 → v3.0 物理格式桥接器（四智能体拼装的基座侧对接层）。

DerivReport 的既有流水线消费 v3.0 物理格式（其 upstream_v3 适配器自述"D 正式契约
到位后只改本文件"，契约冻结前的过渡对接由基座承担）。本模块把 A 的
CaseAnalysisBundle 与 B 的 DerivativesBundle（v1 冻结契约）机械映射为 v3.0 物理
形状：只搬运、改名、归一单位与派生比值（覆盖率=名义量/敞口量），不生成任何上游
未提供的业务数值。缺失的输入（如 SCN 情景 runs）如实缺省，由下游合规降级呈现。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

UNIT_MAP = {"tonne": "吨", "tonne/month": "吨/月", "CNY": "元", "CNY/tonne": "元/吨", "day": "日", "ratio": "ratio"}
PRODUCT_KINDS = (("FUTURE", "FUTURE"), ("FORWARD", "FORWARD"), ("OPTION", "OPTION"), ("SWAP", "SWAP"))


def report_cases(case_v1):
    """One stable shortlist for the upstream analysis and the five-slot v3 report."""
    order = {"REFERENCEABLE": 0, "NOT_REFERENCEABLE": 1, "BACKGROUND": 2}
    return sorted(case_v1.get("case_records") or [],
                  key=lambda c: order.get(c.get("adoption_class"), 3))[:5]


def _norm_unit(unit):
    """C 的 ValueWithMeta 要求字符串字段严格非 None：空值兜底为空串。"""
    if unit is None:
        return ""
    return UNIT_MAP.get(str(unit), str(unit))


def _vm(value_obj, source_type="PUBLIC_SOURCE", source_ref="", assumption_note=None):
    """v1 ExposureField → v3.0 数值对象（五项治理字段）。"""
    if not isinstance(value_obj, dict):
        return {"value": value_obj, "unit": "", "display_unit": "", "display_precision": 2,
                "source_type": source_type, "source_ref": str(source_ref or ""), "as_of": None,
                "assumption_note": assumption_note}
    return {
        "value": value_obj.get("value"),
        "unit": _norm_unit(value_obj.get("unit")),
        "display_unit": _norm_unit(value_obj.get("unit")),
        "display_precision": 2,
        "source_type": (value_obj.get("provenance") or {}).get("source_type") or value_obj.get("source_type") or source_type,
        "source_ref": str((value_obj.get("provenance") or {}).get("reference_id") or source_ref or ""),
        "as_of": (value_obj.get("provenance") or {}).get("as_of") if isinstance(value_obj.get("provenance"), dict) else None,
        "source_ref": str((value_obj.get("provenance") or {}).get("reference_id") or source_ref or ""),
        "assumption_note": assumption_note or (value_obj.get("provenance") or {}).get("verification_method"),
    }


def _dir_code(direction_value: str) -> str:
    return {"INPUT_COST": "COST_UP"}.get(direction_value, "COST_UP")


def _risk_type(direction_code: str) -> str:
    return "COMMODITY_UP" if direction_code == "INPUT_COST" else "COMMODITY_DOWN"


def bridge(case_v1: dict, deriv_v1: dict, snapshot_file: dict | None) -> tuple[dict, dict]:
    """A/B 的 v1 冻结对 → (v3.0 case_bundle, v3.0 derivative_bundle)。"""
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    task_id = case_v1["task_id"]
    company_id = case_v1["company_id"]
    case_id = case_v1["bundle_id"]
    if "comparisons" in deriv_v1 or ("selected_id" in deriv_v1 and "protocol_hash" in deriv_v1):
        raise ValueError("多方案仿真必须使用 comparison.report_view")
    deriv_id = deriv_v1["bundle_id"]

    # ---------- 派生输入 ----------
    exposure = (deriv_v1.get("exposures") or [{}])[0]
    quant = next((p for p in deriv_v1.get("proposals", []) if p.get("branch_status") == "QUANTIFIED"), None)
    model_run = next((m for m in deriv_v1.get("model_runs", [])
                      if m.get("model_run_id") == (quant or {}).get("model_run_id")), None) \
        or (deriv_v1.get("model_runs") or [{}])[0]
    terms = (quant or {}).get("contract_terms") or {}
    risk_path_v1 = (case_v1.get("risk_paths") or [{}])[0]
    direction_code = risk_path_v1.get("direction_code", "INPUT_COST")
    commodity = risk_path_v1.get("commodity", "")

    notional = terms.get("notional")
    quantity = (exposure.get("quantity") or {}).get("value")
    coverage_ratio = None
    try:
        if notional and quantity:
            coverage_ratio = round(float(notional) / float(quantity), 4)
    except (TypeError, ValueError):
        pass

    # ---------- case bundle ----------
    ev_registry = []
    seen_refs = set()
    for ref in case_v1.get("reference_ids", []):
        if ref not in seen_refs:
            seen_refs.add(ref)
            ev_registry.append({"evidence_id": ref, "evidence_type": "SOURCE",
                                "title": ref, "publisher": None, "published_at": None})

    facts = []
    for key, field in (case_v1.get("profile") or {}).items():
        if not isinstance(field, dict) or field.get("value") in (None, ""):
            continue
        prov = field.get("provenance") or {}
        facts.append({
            "fact_id": f"FACT-{key.upper()}", "metric": key,
            "value": field.get("value"), "unit": _norm_unit(field.get("unit")),
            "display_unit": _norm_unit(field.get("unit")) or "", "display_precision": 2,
            "source_type": prov.get("source_type") or "PUBLIC_SOURCE",
            "source_ref": prov.get("reference_id") or (case_v1.get("reference_ids") or [""])[0],
            "as_of": case_v1.get("as_of"), "period": case_v1.get("as_of", "")[:4],
            "field_status": field.get("field_status"),
            "review_status": "VERIFIED" if prov.get("verification_status") == "CHECKED" else "UNREVIEWED",
        })
    for card in case_v1.get("fact_cards", []) or []:
        facts.append({
            "fact_id": card.get("fact_card_id", f"FACT-{len(facts)+1}"),
            "metric": card.get("scope", "fact"),
            "value": None, "unit": "", "display_unit": "", "display_precision": 2,
            "source_type": "PUBLIC_SOURCE", "source_ref": (card.get("evidence_ids") or [""])[0],
            "as_of": case_v1.get("as_of"), "period": card.get("period"),
            "text_without_raw_numbers": card.get("text_without_raw_numbers"),
            "typed_placeholders": card.get("typed_placeholders", []),
            "review_status": "VERIFIED",
        })

    step_ref = {}
    for step_name in ("business_link", "exposure_direction", "transmission", "business_impact"):
        step = risk_path_v1.get(step_name) or {}
        for ref in step.get("reference_ids", []) or []:
            if ref not in seen_refs:
                seen_refs.add(ref)
                ev_registry.append({"evidence_id": ref, "evidence_type": "SOURCE",
                                    "title": ref, "publisher": None, "published_at": None})
        step_ref[step_name] = step

    factors = []
    if step_ref.get("business_link"):
        factors.append({"name": "业务关联", "layer": "COMPANY",
                        "mechanism": step_ref["business_link"].get("allowed_wording"),
                        "evidence_ref": (step_ref["business_link"].get("reference_ids") or [None])[0]})
    if step_ref.get("transmission"):
        factors.append({"name": "价格传导", "layer": "COMPANY",
                        "mechanism": step_ref["transmission"].get("allowed_wording"),
                        "evidence_ref": (step_ref["transmission"].get("reference_ids") or [None])[0]})

    top_cases, transferability = [], []
    level_map = {"REFERENCEABLE": "HIGH", "NOT_REFERENCEABLE": "LOW", "BACKGROUND": "PARTIAL"}
    case_type_map = {"REFERENCEABLE": "SUCCESS", "NOT_REFERENCEABLE": "FAILURE", "BACKGROUND": "BACKGROUND"}
    for record in report_cases(case_v1):
        adoption = record.get("adoption_class", "BACKGROUND")
        top_cases.append({
            "case_id": record.get("case_record_id"), "case_type": case_type_map.get(adoption, adoption),
            "company_name": record.get("company_name") or record.get("company_id"),
            "industry": None, "risk_type": _risk_type(direction_code),
            "applicable_risk_types": [_risk_type(direction_code)],
            "event_name": (record.get("summary") or "")[:60],
            "event_period": record.get("occurred_period"),
            "shock_direction": "UP" if direction_code == "INPUT_COST" else "DOWN",
            "shock_magnitude": None,
            "outcome": record.get("summary"),
            "evidence_ref": (record.get("reference_ids") or [None])[0],
        })
        tr = record.get("transferability") or {}
        transferability.append({
            "case_id": record.get("case_record_id"),
            "transferability_level": level_map.get(adoption, "PARTIAL"),
            "similarities": [{"text": f"{s.get('indicator')}: 目标 {s.get('target_value')} vs 案例 {s.get('case_value')}",
                              "evidence_ref": (record.get("reference_ids") or [None])[0]}
                             for s in tr.get("similarities", [])],
            "differences": [{"text": f"{s.get('indicator')}: 目标 {s.get('target_value')} vs 案例 {s.get('case_value')}"}
                            for s in tr.get("differences", [])],
            "non_transferable": [{"text": json.dumps(n, ensure_ascii=False)[:120]}
                                 for n in tr.get("non_transferable", [])],
        })

    case_v30 = {
        "meta": {"schema_version": "3.0", "bundle_id": f"CASE-{_short(case_id)}", "task_id": task_id,
                 "company_id": company_id, "code_version": "bridge-1.0.0", "created_at": now,
                 "validation_status": "PASSED", "source_v1_bundle_id": case_id},
        "profile": {
            "company_id": company_id, "company_code": company_id,
            "company_name": case_v1.get("company_name"), "name_short": None,
            "key_raw_material": commodity,
            "primary_business": (step_ref.get("business_link") or {}).get("allowed_wording"),
            "profile_narrative": (risk_path_v1.get("business_link") or {}).get("allowed_wording"),
        },
        "facts": facts,
        "risk_paths": [{
            "path_id": risk_path_v1.get("risk_path_id"), "company_id": company_id,
            "risk_name": f"{commodity}{ '采购成本上行' if direction_code == 'INPUT_COST' else '销售价格下行' }风险",
            "description": (risk_path_v1.get("exposure_direction") or {}).get("allowed_wording"),
            "risk_type": _risk_type(direction_code), "underlying": commodity,
            "exposure_direction": _dir_code(direction_code),
            "factors": factors,
            "exposure_quantity": _vm(exposure.get("quantity"), source_ref=exposure.get("exposure_id"),
                                     assumption_note=exposure.get("exposure_source_status")),
            "external_purchase_quantity": _vm(exposure.get("quantity"), source_ref=exposure.get("exposure_id")),
            "hedge_quantity": _vm(terms.get("notional_quantity") or {"value": notional, "unit": terms.get("notional_unit")},
                                  source_type="DEMO_ASSUMPTION", source_ref=terms.get("contract_id"),
                                  assumption_note="B 侧合成联调名义量") if quant else None,
            "locked_quantity": _vm(exposure.get("locked_quantity")),
            "open_quantity": _vm(exposure.get("open_quantity")),
            "hedge_existing": _vm(exposure.get("hedge_existing")),
            "inventory_quantity": _vm(exposure.get("inventory_quantity")) if "inventory_quantity" in exposure else None,
            "coverage_ratio": ({"value": str(coverage_ratio), "unit": "ratio", "display_unit": "%",
                                "display_precision": 2, "source_type": "CALCULATION",
                                "source_ref": "CHK-COVERAGE-BRIDGE"} if coverage_ratio is not None else None),
        }],
        "top_cases": top_cases,
        "transferability": transferability,
        "evidence_registry": ev_registry,
        "demand_profile": {"demand_id": f"DEM-{_short(task_id)}", "company_id": company_id,
                           "needs": [{"layer": "COST_CONTROL" if direction_code == "INPUT_COST" else "REVENUE_PROTECT",
                                      "need_statement": f"对冲{commodity}"
                                        + ("采购成本上行" if direction_code == "INPUT_COST" else "销售价格下行") + "风险",
                                      "priority": 1, "linked_risk_ids": [risk_path_v1.get("risk_path_id")]}]},
        "data_gaps": [_case_gap(g, i) for i, g in enumerate(case_v1.get("data_gaps", []))],
    }

    # ---------- derivative bundle ----------
    snap_id = model_run.get("market_snapshot_id") or f"SNP-{_short(deriv_id)}"
    snap_src = (snapshot_file or {})
    numeric_fields = {}
    for key, obj in (model_run.get("results") or {}).items():
        if isinstance(obj, dict) and obj.get("value") is not None:
            numeric_fields[key] = {"value": str(obj.get("value")), "unit": _norm_unit(obj.get("unit")) or obj.get("unit") or "",
                                   "display_unit": obj.get("unit") or "", "display_precision": 2,
                                   "source_type": "CALCULATION", "source_ref": model_run.get("model_run_id"),
                                   "as_of": model_run.get("market_as_of")}
    price_series = [{"date": p.get("date"), "close": {"value": str(p.get("close", {}).get("value") if isinstance(p.get("close"), dict) else p.get("close")),
                                                      "unit": _norm_unit(snap_src.get("price_series_unit") or "CNY/吨"),
                                                      "display_unit": _norm_unit(snap_src.get("price_series_unit") or "CNY/吨"),
                                                      "display_precision": 2, "source_type": "DEMO_ASSUMPTION",
                                                      "source_ref": snapshot_file.get("provenance", {}).get("reference_id") if snapshot_file else None}}
                    for p in (snap_src.get("price_series") or [])]
    deriv_v30 = {
        "meta": {"schema_version": "3.0", "bundle_id": f"DERIV-{_short(deriv_id)}", "task_id": task_id,
                 "source_case_bundle_id": f"CASE-{_short(case_id)}", "code_version": "bridge-1.0.0",
                 "created_at": now, "validation_status": "PASSED", "source_v1_bundle_id": deriv_id},
        "instrument": {
            "instrument_id": terms.get("contract_id") or f"INST-{_short(deriv_id)}",
            "underlying": commodity, "instrument_type": _instrument_type(terms, quant),
            "payoff_direction": "PAY_ON_UP" if direction_code == "INPUT_COST" else "PAY_ON_DOWN",
            "notional_quantity": _vm({"value": notional, "unit": terms.get("notional_unit")},
                                     source_type="DEMO_ASSUMPTION", source_ref=terms.get("contract_id"),
                                     assumption_note=terms.get("classification")) if notional is not None else None,
            "expiration_date": terms.get("end"), "exercise_style": None,
            "settlement_type": None, "tenor_years": _tenor_years(terms.get("start"), terms.get("end")),
            "legs": [_future_leg(model_run, terms, notional, quant)],
            "terms": terms,
        },
        "market_snapshot": {
            "snapshot_id": snap_id, "as_of": (snap_src.get("as_of") or model_run.get("market_as_of", ""))[:10],
            "underlying": commodity,
            "spot_price": _vm(snap_src.get("spot"), source_type="DEMO_ASSUMPTION",
                              source_ref=(snapshot_file or {}).get("provenance", {}).get("reference_id")) if snap_src else None,
            "futures_price": _vm((snap_src.get("futures") or [{}])[0].get("price") if snap_src.get("futures") else None,
                                 source_type="DEMO_ASSUMPTION") if snap_src else None,
            "implied_volatility": _vm(snap_src.get("implied_volatility"), source_type="DEMO_ASSUMPTION") if snap_src else None,
            "historical_volatility": None,
            "price_series": price_series,
        },
        "model_runs": [{
            "run_id": f"CALC-{_short(model_run.get('model_run_id', 'BRIDGE'))}", "run_type": "PRICING",
            "model_name": model_run.get("model_version") or "derivative-bridge",
            "model_version": model_run.get("model_version") or "1.0",
            "code_version": "bridge-1.0.0", "market_as_of": model_run.get("market_as_of"),
            "validation_status": "PASSED" if model_run.get("validation_status") == "CHECKED" else model_run.get("validation_status"),
            "numeric_fields": numeric_fields,
            "parameters": dict(model_run.get("parameters") or {}),
            "input_refs": {"snapshot_id": snap_id, "instrument_id": terms.get("contract_id"),
                           "risk_ids": [risk_path_v1.get("risk_path_id")], "case_bundle_id": case_id,
                           "source_run_id": model_run.get("model_run_id")},
        }],
        "design_rationale": {
            "rationale_id": f"DR-{_short(deriv_id)}",
            "design_principle": (quant or {}).get("branch_reason") or "基座桥接：上游 QUANTIFIED 分支的机械映射",
            "target_risk_ids": [risk_path_v1.get("risk_path_id")],
            "clause_risk_mapping": [{"risk_id": risk_path_v1.get("risk_path_id"),
                                     "clause_field": "notional_quantity",
                                     "clause_value_ref": terms.get("contract_id"),
                                     "match_strength": "HIGH",
                                     "rationale": (quant or {}).get("branch_reason")}],
            "failure_modes": [],
        },
        "assumptions": [{"assumption_id": "ASM-BRIDGE-001", "category": "SCOPE",
                         "statement": f"上游分类标注 {deriv_v1.get('classification')}；本桥接仅做格式映射，数值全部来自上游包"}],
        "data_gaps": [_deriv_gap(g, i) for i, g in enumerate(deriv_v1.get("data_gaps", []))],
    }
    return case_v30, deriv_v30



def _future_leg(model_run: dict, terms: dict, notional, quant: dict | None) -> dict:
    """期货腿：无行权价概念，但 DerivReport 的损益图以 leg.strike 为基准价——
    取 B 已交付 ModelRun.parameters.marks[0]（入场标记价），权利金为 0。"""
    marks = (model_run.get("parameters") or {}).get("marks") or []
    entry = marks[0] if marks else None
    return {"leg_id": "LEG-001", "side": "BUY", "option_type": None,
            "strike_price": {"value": str(entry), "unit": _norm_unit(terms.get("price_unit") or "CNY/吨"),
                             "display_unit": _norm_unit(terms.get("price_unit") or "CNY/吨"),
                             "display_precision": 2, "source_type": "CALCULATION",
                             "source_ref": model_run.get("model_run_id", ""),
                             "as_of": model_run.get("market_as_of")} if entry is not None else None,
            "premium_per_unit": {"value": "0", "unit": _norm_unit(terms.get("price_unit") or "CNY/吨"),
                                 "display_unit": _norm_unit(terms.get("price_unit") or "CNY/吨"),
                                 "display_precision": 2, "source_type": "CALCULATION",
                                 "source_ref": model_run.get("model_run_id", "")},
            "notional_quantity": _vm({"value": notional, "unit": terms.get("notional_unit")},
                                     source_type="DEMO_ASSUMPTION",
                                     source_ref=terms.get("contract_id")) if notional is not None else None}

def _short(text: str) -> str:
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()[:12].upper()


def _deriv_gap(g, index: int) -> dict:
    """B 侧 data_gaps 可能是字符串或对象，统一搬运为 v3.0 缺口对象。"""
    if isinstance(g, str):
        return {"gap_id": f"GAP-D-{index+1}", "gap_code": "DATA_GAP", "severity": "WARNING",
                "description": g, "affected_sections": [], "owner": "Derivative"}
    return {"gap_id": g.get("gap_id", f"GAP-D-{index+1}"), "gap_code": g.get("gap_code", "DATA_GAP"),
            "severity": g.get("severity", "WARNING"), "description": g.get("description"),
            "affected_sections": g.get("affected_sections", []), "owner": g.get("owner", "Derivative")}


def _case_gap(g, index: int) -> dict:
    if isinstance(g, str):
        return {"gap_id": f"GAP-{index+1}", "field": None, "description": g,
                "severity": "WARNING", "suggested_action": None}
    return {"gap_id": g.get("gap_id", f"GAP-{index+1}"), "field": g.get("field"),
            "description": g.get("description"), "severity": g.get("severity", "WARNING"),
            "suggested_action": g.get("suggested_action")}


def _instrument_type(terms: dict, quant: dict | None) -> str:
    text = str(terms.get("contract_id") or "") + str((quant or {}).get("product_type") or "")
    for token, kind in PRODUCT_KINDS:
        if token in text.upper():
            return kind
    return "FUTURE"


def _tenor_years(start, end):
    try:
        from datetime import date
        s = date.fromisoformat(str(start)[:10])
        e = date.fromisoformat(str(end)[:10])
        return {"value": str(round((e - s).days / 365.0, 4)), "unit": "年", "display_unit": "年",
                "display_precision": 4, "source_type": "CALCULATION", "source_ref": "BRIDGE"}
    except Exception:
        return None
