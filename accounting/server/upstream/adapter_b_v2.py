"""把 Derivative Agent 的 DerivativesBundle v2.0 转成 HAA 可导入结构。

原则：
- 只做字段映射，不改数字。
- 商品工具数量用 lots × multiplier，不用 notional（名义金额）。
- 实际指定量用 designated_quantity，不用 available_for_designation。
- 保留来源字段，便于审计。
"""

from __future__ import annotations

from decimal import Decimal


INSTRUMENT_KIND = {
    "FUTURE": "futures",
    "FORWARD": "forward",
    "OPTION": "option",
    "SWAP": "swap",
    "NON_DERIVATIVE": "non_derivative",
}

PRODUCT_LABEL = {
    "FUTURE": "期货",
    "FORWARD": "远期",
    "OPTION": "期权",
    "SWAP": "互换",
}

HEDGE_TYPE = {
    "CASH_FLOW_HEDGE": "cash_flow",
    "FAIR_VALUE_HEDGE": "fair_value",
    "NET_INVESTMENT_HEDGE": "net_investment",
    "CASH_FLOW": "cash_flow",
    "FAIR_VALUE": "fair_value",
    "NET_INVESTMENT": "net_investment",
}

ITEM_KIND = {
    "FORECAST_TRANSACTION": "forecast",
    "FIRM_COMMITMENT": "commitment",
    "ASSET": "asset",
    "LIABILITY": "liability",
    "NET_INVESTMENT": "net_investment",
    "FORECAST": "forecast",
}

RISK = {
    "COMMODITY": "commodity",
    "FX": "fx",
    "FOREIGN_EXCHANGE": "fx",
    "INTEREST_RATE": "rate",
    "RATE": "rate",
}


def _enum(value, mapping, default=None):
    if value is None:
        return default
    key = str(value).strip()
    return mapping.get(key, mapping.get(key.upper(), default if default is not None else key.lower()))


def _value(value, unit=None):
    return {"value": value, "unit": unit}


def _date(value):
    if value is None:
        return None
    return str(value)[:10]


def _number(value):
    if value is None:
        return None
    return str(value)


def _unit_quantity(exposure):
    return exposure.get("quantity_unit") or ""


def _direction(exposure):
    """B 的 adverse_price_direction 只表达不利方向，不直接等于采购/销售方向。

    这里只在明确 INPUT 场景（采购、存货、成本上行）时映射为 INPUT_COST；
    其他情况保留 UNKNOWN，避免把销售错记成采购。
    """
    if exposure.get("direction"):
        return exposure["direction"]
    adverse = str(exposure.get("adverse_price_direction") or "").upper()
    item = exposure.get("hedged_item") or {}
    account = str(item.get("account") or "")
    if adverse == "UP" and ("存货" in account or item.get("kind") in ("FORECAST_TRANSACTION", "FORECAST")):
        return "INPUT_COST"
    return "UNKNOWN"


def _contract_terms(bundle):
    raw = dict(bundle.get("contract_terms") or {})
    if not raw:
        return None
    lots = raw.get("lots")
    multiplier = raw.get("multiplier", 1)
    original_notional = raw.get("notional")
    raw["instrument_kind"] = _enum(raw.get("instrument_kind"), INSTRUMENT_KIND)
    source_kind = str((bundle.get("contract_terms") or {}).get("instrument_kind", "")).upper()
    raw["product_type"] = PRODUCT_LABEL.get(source_kind)
    if lots is not None:
        quantity = Decimal(str(lots)) * Decimal(str(multiplier))
        raw["notional"] = str(quantity)
        raw["notional_quantity"] = str(quantity)
    raw["notional_amount"] = _number(original_notional)
    return raw


def _model_runs(bundle):
    runs = []
    for run in bundle.get("model_runs", []):
        item = dict(run)
        results = dict(item.get("results") or {})
        # 保留原始符号和值，不做重算。
        item["results"] = results
        runs.append(item)
    return runs


def to_hAA_derivatives(bundle: dict) -> dict:
    """返回 HAA 的 derivatives 结构（字段名与 bundles.import_package 对齐）。"""
    terms = _contract_terms(bundle)
    exposures = []
    for source in bundle.get("exposures", []):
        unit = _unit_quantity(source)
        hedged = dict(source.get("hedged_item") or bundle.get("hedged_item") or {})
        hedged["kind"] = _enum(hedged.get("kind"), ITEM_KIND)
        hedged["hedge_type"] = _enum(hedged.get("hedge_type"), HEDGE_TYPE)
        hedged["risk"] = _enum(hedged.get("risk"), RISK)
        hedged["maturity"] = _date(hedged.get("maturity") or (terms or {}).get("end"))
        exposures.append({
            "exposure_id": source["exposure_id"],
            "commodity_role": _value(source.get("commodity_id") or source.get("commodity_name") or "商品", unit),
            "direction": _value(_direction(source), unit),
            "quantity": _value(source.get("quantity"), unit),
            "tenor": _value(_date(hedged.get("maturity") or (terms or {}).get("end")), None),
            "price_basis": _value((terms or {}).get("price"), f"{(terms or {}).get('currency', '')}/{unit}".strip("/")),
            "locked_quantity": _value(source.get("locked_quantity", 0), unit),
            "open_quantity": _value(source.get("open_quantity", 0), unit),
            "unreconciled_quantity": _value(source.get("unreconciled_quantity", 0), unit),
            "hedge_existing": _value(source.get("hedge_existing", 0), unit),
            "available_for_designation": _value(source.get("available_for_designation", 0), unit),
            "designated_quantity": _value(source.get("designated_quantity", 0), unit),
            "hedge_coverage_basis": "OPEN_ONLY",
            "hedge_coverage_basis_detail": source.get("hedge_coverage_basis"),
            "hedged_item": hedged,
            "exposure_source_status": source.get("exposure_source_status", "UNKNOWN"),
        })

    proposals = []
    for source in bundle.get("proposals", []):
        proposal = dict(source)
        proposal["branch_status"] = str(proposal.get("branch_status", "")).upper()
        proposal["product_type"] = PRODUCT_LABEL.get(str(proposal.get("product_type", "")).upper(), proposal.get("product_type"))
        if terms and proposal.get("contract_id") == terms.get("contract_id"):
            proposal["contract_terms"] = terms
        proposals.append(proposal)

    return {
        "kind": "DerivativesBundle",
        "schema_version": "1.0",
        "source_schema_version": bundle.get("schema_version"),
        "bundle_id": bundle.get("bundle_id"),
        "task_id": bundle.get("task_id"),
        "case_bundle_id": bundle.get("case_bundle_id"),
        "company_id": bundle.get("company_id"),
        "as_of": _date(bundle.get("as_of")),
        "generation_id": bundle.get("generation_id"),
        "input_version": bundle.get("input_version"),
        "input_hash": bundle.get("input_hash"),
        "producer_node": bundle.get("producer_node"),
        "reference_ids": bundle.get("reference_ids", []),
        "status": bundle.get("status"),
        "exposures": exposures,
        "proposals": proposals,
        "model_runs": _model_runs(bundle),
        "data_gaps": bundle.get("data_gaps", []),
        "synthetic": bundle.get("synthetic", bundle.get("classification") == "SYNTHETIC_TEST_ONLY"),
    }


def to_payload(case: dict, bundle: dict, report: dict | None = None) -> dict:
    return {"case": case, "derivatives": to_hAA_derivatives(bundle), "report": report}
