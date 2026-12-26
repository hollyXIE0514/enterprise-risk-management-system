"""N5：四层核验 + 规则（确定性）。

M1：跑核验层规则（V31/V32/V34/V37/V41/QTY）+ 承接 N4 的占位符阻断。
数字双向比对（V13/V14）在 M1 后续细化；占位符机制已保证数值只来自治理字段。
"""

from __future__ import annotations

from ...config import settings
from ...render.terms import find_english_tokens
from ...rules import blocking, run_rules
from ...verify.disclosure import check_disclaimer
from ...verify.numeric import find_raw_numbers
from ...verify.semantic import verify_claims
from ..state import ReportState, get_view, model_calls_allowed

_VERIFY_RULES = [
    "V02_refs_resolvable",
    "V03_tenor",
    "V05_coverage_basis",
    "V06_scenario_cashflow",
    "V07_scenario_types",
    "V09_shock_sign",
    "V10_case_risk_types",
    "V13_premium_consistency",
    "V16_price_series",
    "V18_unit_enum",
    "V19_gamma_precision",
    "V20_no_prerounding",
    "V21_nominal_three_way",
    "V22_cost_qualitative",
    "V23_legs_premium",
    "V25_price_stats",
    "V31_lock_split",
    "V32_hedge_not_exceed_exposure",
    "V34_scenario_computable",
    "V37_direction_consistency",
    "V41_coverage_denominator",
    "QTY_minimum_counts",
]


def n5_verify(state: ReportState) -> dict:
    view = get_view(state)

    results = run_rules({"view": view}, rule_ids=_VERIFY_RULES)
    verification_records = [
        {
            "rule_id": r.rule_id,
            "severity": r.severity.value,
            "passed": r.passed,
            "message": r.message,
            "path": r.path,
        }
        for r in results
    ]

    blk = blocking(results)
    blocking_records = [
        {
            "claim_id": None,
            "rule_id": r.rule_id,
            "reason": r.message,
            "severity": "BLOCKING",
        }
        for r in blk
    ]

    # 四层核验（确定性部分）：① LLM 漏写数值 ④ 免责声明模板
    for c in state.get("claims", []):
        raw = find_raw_numbers(c.get("claim_text", ""))
        if raw:
            blocking_records.append(
                {
                    "claim_id": c["claim_id"],
                    "rule_id": "N5_RAW_NUMBER",
                    "reason": f"LLM 漏写数值 {raw}",
                    "severity": "BLOCKING",
                }
            )
        if c.get("claim_type") == "DISCLAIMER" and not check_disclaimer(c.get("claim_text", "")):
            blocking_records.append(
                {
                    "claim_id": c["claim_id"],
                    "rule_id": "N5_DISCLAIMER",
                    "reason": "免责声明非模板",
                    "severity": "BLOCKING",
                }
            )
        # N4 resolves typed references. Inspect visible prose, not the field names
        # inside verified placeholders. Unresolved references still block at N4.
        prose = (state.get("provenance") or {}).get(c["claim_id"], c.get("claim_text", ""))
        en_tokens = find_english_tokens(prose)
        if en_tokens:
            blocking_records.append(
                {
                    "claim_id": c["claim_id"],
                    "rule_id": "N5_EN_FIELD_NAME",
                    "reason": f"正文出现英文字段名/缩写 {en_tokens}，须改为中文专业名词",
                    "severity": "BLOCKING",
                }
            )

    # 精炼版发布前合约一致性核对：主方案的权利义务必须与实际输入合约一致
    from ...report_spec import REPORT_EDITION_LITE, normalize_edition

    if normalize_edition(state.get("report_edition")) == REPORT_EDITION_LITE:
        from ...lite_facts import contract_mismatches_claims

        for mismatch in contract_mismatches_claims(view, state.get("claims") or []):
            blocking_records.append(
                {
                    "claim_id": mismatch.get("claim_id"),
                    "block_id": mismatch.get("block_id"),
                    "rule_id": "N5_PLAN_CONTRACT_MISMATCH",
                    "reason": mismatch.get("reason", "主推方案与输入合约不一致"),
                    "severity": "BLOCKING",
                    "dimension": mismatch.get("dimension"),
                    "facts": mismatch.get("facts"),
                }
            )

    # 承接 N4 的占位符阻断
    blocking_records.extend(state.get("blocking", []))

    # N5.5 引用语义核验（默认只告警；SEMANTIC_BLOCK_RATIO>0 时才阻断）
    claims = state.get("claims") or []
    semantic: dict = {"engine": "skipped", "total": 0, "results": []}
    from ..state import live_record
    live = live_record(state)
    if live and state.get("review_decision")!="edit":
        semantic = live["semantic"]
        if (semantic["unsupported"] or {x["claim_id"] for x in semantic["results"]} !=
                {c["claim_id"] for c in claims if c.get("research_ai")}):
            raise ValueError("语义核验未通过或主张已变更")
    elif settings.SEMANTIC_ENABLED and claims and model_calls_allowed(state):
        checked, options = claims, {}
        if state.get("research_ai"):
            from ...claims.research_ai import key_for_copy
            # Only model-authored claims are submitted. Manual edits remain local.
            checked = [c for c in claims if c.get("research_ai")] if state.get("review_decision")!="edit" else []
            if checked:
                options["api_key"] = key_for_copy(state)
        elif state.get("model_writing") and not live:
            # 主链路只把模型扩写的主张送入语义核验，确定性模板仍由锚点规则约束。
            checked = [c for c in claims if c.get("research_ai")] or checked
        if checked:
            semantic = verify_claims(checked, view, task_id=state.get("task_id", ""), **options)
        threshold = settings.SEMANTIC_BLOCK_RATIO
        if threshold > 0 and semantic.get("unsupported_ratio", 0) >= threshold:
            for item in semantic.get("results") or []:
                if str(item.get("verdict")).upper() != "UNSUPPORTED":
                    continue
                blocking_records.append(
                    {
                        "claim_id": item.get("claim_id"),
                        "rule_id": "N5_SEMANTIC",
                        "reason": f"引用不支持主张：{item.get('reason', '')}",
                        "severity": "BLOCKING",
                    }
                )

    # 缺章闸门：补跑后仍缺失的章节不允许出稿（否则正式件会缺章而无人发现）
    gap = list(state.get("claims_gap") or [])
    if gap:
        blocking_records.append(
            {
                "claim_id": None,
                "rule_id": "N5_CHAPTER_MISSING",
                "reason": f"以下章节未生成内容：{'、'.join(gap)}",
                "severity": "BLOCKING",
            }
        )

    result = {
        "verification_records": verification_records,
        "blocking": blocking_records,
        "removable": [],
        "semantic": semantic,
    }
    if gap:
        result["outcome"] = "VALIDATION_FAILED"
        result["gap_codes"] = ["CHAPTER_MISSING"]
    return result
