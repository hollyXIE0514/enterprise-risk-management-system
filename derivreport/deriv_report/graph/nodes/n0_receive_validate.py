"""N0：接收与校验（确定性）。

v4.0 §5.3：包加载 → 版本协商(适配器) → 入口规则 → 四索引。
入口规则 V08/V38/V40/V04/V17 任一 BLOCKING → VALIDATION_FAILED 早退。
"""

from __future__ import annotations

import json
from pathlib import Path

from ...adapters.upstream_v3 import ContractViolationError, build_logical_view
from ...rules import blocking, run_rules
from ...security.injection import injection_scan
from ..state import ReportState

_ENTRY_RULES = [
    "V01_bundle_id_unique",
    "V08_schema_version",
    "V38_source_bundle_match",
    "V40_validation_status",
    "V04_required_external_purchase",
    "V17_vol_range",
]


def _build_indexes(view) -> dict:
    """四索引（v4.0 §5.3）：ref_id / case_id / path_id / fact_id。"""
    model_refs = {view.pricing_result.run_id: view.pricing_result}
    model_refs.update({s.run_id: s for s in view.scenarios})
    model_refs[view.coverage_check.run_id] = view.coverage_check
    model_refs[view.direction_check.run_id] = view.direction_check
    return {
        "model_refs": model_refs,
        "case_records": {c.case_id: c for c in view.case_records},
        "risk_paths": {p.path_id: p for p in view.risk_paths},
        "facts": {f.fact_id: f for f in view.company_facts if f.fact_id},
    }


def n0_receive_validate(state: ReportState) -> dict:
    refs = state.get("input_refs", {})
    case_path = refs.get("case_bundle_path")
    deriv_path = refs.get("derivative_bundle_path")
    if not case_path or not deriv_path:
        return {"outcome": "SYSTEM_ERROR", "gap_codes": ["DATA_GAP"]}

    try:
        case = json.loads(Path(case_path).read_text(encoding="utf-8"))
        deriv = json.loads(Path(deriv_path).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"outcome": "SYSTEM_ERROR", "gap_codes": ["DATA_GAP"]}

    try:
        view = build_logical_view(case, deriv)
    except ContractViolationError:
        return {"outcome": "CONTRACT_VIOLATION", "gap_codes": ["CONTRACT_VIOLATION"]}

    # 入口规则
    ctx = {"view": view, "case_bundle": case, "derivative_bundle": deriv}
    results = run_rules(ctx, rule_ids=_ENTRY_RULES)
    blk = blocking(results)
    if blk:
        return {
            "outcome": "VALIDATION_FAILED",
            "gap_codes": [r.rule_id for r in blk],
            "verification_records": [
                {
                    "rule_id": r.rule_id,
                    "severity": r.severity.value,
                    "message": r.message,
                    "path": r.path,
                }
                for r in results
            ],
        }

    # 注入扫描（untrusted 自由文本：画像叙述/证据摘录/设计说明）
    untrusted_texts = [view.company_profile.profile_narrative, view.design_rationale.narrative]
    untrusted_texts += [e.excerpt for e in view.evidence_index.company_refs + view.evidence_index.context_refs]
    findings: list[str] = []
    for t in untrusted_texts:
        if t:
            findings.extend(injection_scan(t))

    return {
        # 存 JSON 字符串：避免 LangGraph msgpack 序列化 pydantic 模型失真
        "logical_view": view.model_dump_json(),
        "outcome": "SUCCESS",
        "gap_codes": [],
        "injection_findings": findings,
    }
