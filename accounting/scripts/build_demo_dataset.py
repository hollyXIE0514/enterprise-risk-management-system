"""生成可替换的演示数据集：三个虚构案例，结构与上游真实包一致。"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "examples" / "demo-dataset"


def risk_path(company_id: str, commodity: str, direction: str, ref: str) -> dict:
    return {
        "risk_path_id": f"RP-{company_id}",
        "commodity": commodity,
        "direction_code": direction,
        "business_link": {
            "support_type": "DIRECT_SOURCE", "company_id": company_id, "period": "2026-12",
            "reference_ids": [ref], "unknown_conditions": [],
            "allowed_wording": f"该主体存在{commodity}相关业务，有内部记录为证。",
        },
        "exposure_direction": {
            "support_type": "CONDITIONAL_INFERENCE", "company_id": company_id, "period": "2027-06",
            "reference_ids": [ref], "inference_conditions": ["存在未来需求"],
            "unknown_conditions": ["锁价比例"],
            "allowed_wording": f"若{commodity}价格波动且未锁价，成本或收入可能受影响。",
        },
        "transmission": {
            "support_type": "CONDITIONAL_INFERENCE", "company_id": company_id, "period": "2027-06",
            "reference_ids": [ref], "inference_conditions": ["售价不能同步传导"],
            "unknown_conditions": ["转嫁能力"], "allowed_wording": "若价格波动且无法转嫁，毛利可能变化。",
        },
        "business_impact": {
            "support_type": "CONDITIONAL_INFERENCE", "company_id": company_id, "period": "2027-06",
            "reference_ids": [ref], "inference_conditions": ["未做对冲"],
            "unknown_conditions": ["实际现金流"], "allowed_wording": "若未对冲，经营现金流可能承压。",
        },
    }


def make_case(case_id: str, task_id: str, generation_id: str, company_id: str,
              company_name: str, commodity: str, direction: str, as_of: str = "2026-12-31") -> tuple[dict, dict, dict]:
    ref = f"EV-{company_id}"
    case = {
        "kind": "CaseAnalysisBundle", "schema_version": "1.0", "bundle_id": case_id,
        "task_id": task_id, "company_id": company_id, "company_name": company_name,
        "as_of": as_of, "generation_id": generation_id, "input_version": 1,
        "input_hash": "demo", "producer_node": "riskcase", "reference_ids": [ref],
        "outcome": "SUCCESS", "identity_status": "CONFIRMED",
        "risk_paths": [risk_path(company_id, commodity, direction, ref)],
        "fact_cards": [], "case_records": [], "data_gaps": [],
    }
    return case, None, None


def make_derivatives(task_id: str, generation_id: str, company_id: str, case_bundle_id: str,
                     exposure_id: str, commodity: str, direction: str, unit: str,
                     quantity: float, locked: float, open_qty: float, hedge_existing: float,
                     contract_id: str, product_type: str, instrument_kind: str, notional: float,
                     currency: str, price: float, start: str, end: str,
                     counterparty: str, rating: str, hedge_type: str, item_kind: str,
                     account: str, risk: str, model_fv: float, model_pv: float) -> dict:
    model_id = f"MR-{company_id}"
    proposal_id = f"PRO-{company_id}"
    return {
        "kind": "DerivativesBundle", "schema_version": "1.0",
        "bundle_id": f"DERIV-{company_id}", "task_id": task_id, "company_id": company_id,
        "as_of": "2026-12-31", "generation_id": generation_id, "input_version": 1,
        "input_hash": "demo", "producer_node": "derivative", "reference_ids": [f"EV-{company_id}"],
        "case_bundle_id": case_bundle_id,
        "exposures": [{
            "exposure_id": exposure_id,
            "commodity_role": {"value": commodity, "unit": unit},
            "direction": {"value": direction},
            "quantity": {"value": quantity, "unit": unit},
            "tenor": {"value": end, "unit": None},
            "price_basis": {"value": str(price), "unit": f"{currency}/{unit}"},
            "locked_quantity": {"value": locked, "unit": unit},
            "open_quantity": {"value": open_qty, "unit": unit},
            "unreconciled_quantity": {"value": 0, "unit": unit},
            "hedge_existing": {"value": hedge_existing, "unit": unit},
            "hedge_coverage_basis": "OPEN_ONLY",
            "hedged_item": {"kind": item_kind, "account": account, "maturity": end,
                            "hedge_type": hedge_type, "risk": risk},
            "exposure_source_status": "USER_PROVIDED_UNCORROBORATED",
        }],
        "proposals": [{
            "proposal_id": proposal_id, "exposure_id": exposure_id, "product_type": product_type,
            "contract_id": contract_id, "terms_version": "T1", "branch_status": "QUANTIFIED",
            "branch_reason": "条款、行情、敞口齐备，模型验证通过。", "model_run_id": model_id,
            "contract_terms": {
                "contract_id": contract_id, "terms_version": "T1", "instrument_kind": instrument_kind,
                "notional": notional, "currency": currency, "start": start, "end": end,
                "price": str(price), "direction": "sell" if direction == "OUTPUT_REVENUE" else "short",
                "multiplier": "1", "settlement": "cash", "counterparty": counterparty,
                "credit_rating": rating,
            },
        }],
        "model_runs": [{
            "model_run_id": model_id, "validation_status": "CHECKED", "market_as_of": "2026-12-31",
            "results": {"instrument_fv": model_fv, "hedged_pv": model_pv},
        }],
    }


def make_report(task_id: str, generation_id: str, company_id: str, case_id: str, deriv_id: str) -> dict:
    return {
        "kind": "DerivReportResult", "schema_version": "1.0", "bundle_id": f"REPORT-{company_id}",
        "task_id": task_id, "company_id": company_id, "as_of": "2026-12-31",
        "generation_id": generation_id, "input_version": 1, "input_hash": "demo",
        "producer_node": "derivreport", "case_bundle_id": case_id, "derivatives_bundle_id": deriv_id,
        "report_type": "QUANTITATIVE_RESEARCH", "report_status": "REPORT_READY",
        "validation_results": ["PASS"],
        "branch_statuses": [{"proposal_id": f"PRO-{company_id}", "exposure_id": f"EXP-{company_id}", "branch_status": "QUANTIFIED"}],
        "chapters": [], "claim_mappings": [],
    }


SPECS = [
    dict(company_id="CABLE-001", company_name="合成电缆厂", commodity="电解铜", direction="INPUT_COST",
         exposure_id="EXP-CABLE-001", unit="吨", quantity=100, locked=60, open_qty=40, hedge_existing=0,
         contract_id="CU-2601", product_type="期货", instrument_kind="futures", notional=40,
         currency="CNY", price=72000, start="2026-12-01", end="2027-03-31",
         counterparty="合成期货公司", rating="AA", hedge_type="cash_flow", item_kind="forecast",
         account="存货", risk="commodity", model_fv=36000, model_pv=-30000),
    dict(company_id="TRADE-001", company_name="合成外贸公司", commodity="美元", direction="OUTPUT_REVENUE",
         exposure_id="EXP-TRADE-001", unit="USD", quantity=1000000, locked=0, open_qty=1000000,
         hedge_existing=0, contract_id="FX-2601", product_type="远期", instrument_kind="forward",
         notional=1000000, currency="USD", price=7.18, start="2026-12-01", end="2027-06-30",
         counterparty="合成银行", rating="AA+", hedge_type="cash_flow", item_kind="forecast",
         account="被套期项目", risk="fx", model_fv=72000, model_pv=-60000),
    dict(company_id="CHEM-001", company_name="合成化工公司", commodity="甲醇", direction="INPUT_COST",
         exposure_id="EXP-CHEM-001", unit="吨", quantity=500, locked=200, open_qty=300,
         hedge_existing=50, contract_id="ME-2601", product_type="期货", instrument_kind="futures",
         notional=250, currency="CNY", price=2500, start="2026-12-01", end="2027-03-31",
         counterparty="合成期货公司", rating="AA", hedge_type="fair_value", item_kind="asset",
         account="存货", risk="commodity", model_fv=30000, model_pv=-25000),
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cases = []
    for idx, spec in enumerate(SPECS, start=1):
        task_id = f"TASK-DEMO-{idx:03d}"
        generation_id = f"GEN-DEMO-{idx:03d}"
        case_id = f"CASE-DEMO-{idx:03d}"
        case, _, _ = make_case(case_id, task_id, generation_id, spec["company_id"],
                               spec["company_name"], spec["commodity"], spec["direction"])
        deriv = make_derivatives(
            task_id, generation_id, spec["company_id"], case_id, spec["exposure_id"],
            spec["commodity"], spec["direction"], spec["unit"], spec["quantity"], spec["locked"],
            spec["open_qty"], spec["hedge_existing"], spec["contract_id"], spec["product_type"],
            spec["instrument_kind"], spec["notional"], spec["currency"], spec["price"],
            spec["start"], spec["end"], spec["counterparty"], spec["rating"],
            spec["hedge_type"], spec["item_kind"], spec["account"], spec["risk"],
            spec["model_fv"], spec["model_pv"],
        )
        report = make_report(task_id, generation_id, spec["company_id"], case_id, deriv["bundle_id"])
        rel = OUT / "cases" / f"TASK-DEMO-{idx:03d}"
        rel.mkdir(parents=True, exist_ok=True)
        for name, payload in (("case.json", case), ("derivatives.json", deriv), ("report.json", report)):
            (rel / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        cases.append({"taskId": task_id, "dir": f"cases/TASK-DEMO-{idx:03d}"})

    manifest = {
        "dataset_id": "DEMO-2026-12", "version": "1.0", "source": "SYNTHETIC",
        "as_of": "2026-12-31", "cases": cases,
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"generated {len(cases)} cases at {OUT}")


if __name__ == "__main__":
    main()
