"""N2：主张构建（M3：LLM 结构化输出，带确定性桩降级）。

LLM 失败 / 无 key → 回退到确定性示例 claims（不静默兜底，记 trace）。
"""

from __future__ import annotations

from ...claims.builder import (
    LAST_AUTOFIXES,
    LAST_BUDGET_EXCEEDED,
    LAST_MISSING_CHAPTERS,
    build_claims_with_llm,
)
from ..state import ReportState


def _stub_claims() -> list[dict]:
    """确定性示例 claims（无数值接触，数值全占位符）。"""
    return [
        {
            "claim_id": "CLAIM-0001",
            "section_id": "S01",
            "claim_text": (
                "本报告评估标的碳酸锂的风险管理方案，覆盖率 {{mr:CHK-002.coverage_ratio}}，"
                "未覆盖敞口 {{mr:CHK-002.uncovered_quantity}}。"
            ),
            "claim_type": "MODEL_RESULT",
            "criticality": "BLOCKING",
            "anchor_refs": ["CHK-002.coverage_ratio", "CHK-002.uncovered_quantity"],
        },
        {
            "claim_id": "CLAIM-0002",
            "section_id": "S02",
            "claim_text": (
                "企业 2025 年营收 {{fact:FACT-FIN-001}}，2025 年归母净利 {{fact:FACT-FIN-002}}。"
            ),
            "claim_type": "FACT",
            "criticality": "BLOCKING",
            "anchor_refs": ["FACT-FIN-001", "FACT-FIN-002"],
        },
        {
            "claim_id": "CLAIM-0003",
            "section_id": "S05",
            "claim_text": (
                "可比案例 2022 年锂价暴涨，冲击幅度 {{case:CASE-A01.shock_magnitude}}，"
                "该案例企业未使用衍生品，成本被严重挤压。"
            ),
            "claim_type": "CASE_CONCLUSION",
            "criticality": "BLOCKING",
            "anchor_refs": ["CASE-A01.shock_magnitude"],
        },
        {
            "claim_id": "CLAIM-0004",
            "section_id": "S07",
            "claim_text": (
                "拟议领式期权结构，买入看涨执行价 {{mr:CALC-001.strike}}，"
                "卖出看跌执行价 {{mr:CALC-001.put_strike}}，名义量 {{mr:CALC-001.notional_quantity}}。"
            ),
            "claim_type": "MODEL_RESULT",
            "criticality": "BLOCKING",
            "anchor_refs": ["CALC-001.strike", "CALC-001.put_strike", "CALC-001.notional_quantity"],
        },
        {
            "claim_id": "CLAIM-0005",
            "section_id": "S09",
            "claim_text": (
                "两腿净权利金单价 {{mr:CALC-001.price}}，权利金总额 {{mr:CALC-001.premium_total}}，"
                "最大损失 {{mr:CALC-001.max_loss}}，盈亏平衡价 {{mr:CALC-001.breakeven}}。"
            ),
            "claim_type": "MODEL_RESULT",
            "criticality": "BLOCKING",
            "anchor_refs": ["CALC-001.price", "CALC-001.premium_total", "CALC-001.max_loss", "CALC-001.breakeven"],
        },
        {
            "claim_id": "CLAIM-0006",
            "section_id": "S12",
            "claim_text": "本报告结论仅为风险管理评估，不构成任何投资或交易建议。",
            "claim_type": "DISCLAIMER",
            "criticality": "BLOCKING",
            "anchor_refs": [],
        },
    ]


def _disclaimer_claim() -> dict:
    """免责声明固定模板（v4.0 §9.6：免责整段引用，禁止 LLM 生成）。"""
    return {
        "claim_id": "CLAIM-DISCLAIMER",
        "section_id": "S12",
        "claim_text": "本报告结论仅为风险管理评估，不构成任何投资或交易建议。",
        "claim_type": "DISCLAIMER",
        "criticality": "BLOCKING",
        "anchor_refs": [],
    }


def _renumber(claims: list[dict]) -> list[dict]:
    """全局唯一 claim_id（LLM 每章都从 0001 起编，必须由代码统一重编号）。"""
    for index, claim in enumerate(claims, start=1):
        claim["claim_id"] = f"CLAIM-{index:04d}"
    return claims


def _n2_lite(state: ReportState) -> dict:
    """精炼版主张路径：确定性八章底稿 + 在线扩写/在线研究稿。"""
    from ...claims import lite as lite_claims
    from ...report_spec import REPORT_EDITION_LITE, normalize_edition  # noqa: F401
    from ..state import get_view, live_record

    view = get_view(state)
    claims = lite_claims.claims(view, report_type=state.get("report_type"))
    ai = False
    if state.get("local_simulation"):
        live = live_record(state)
        if live:
            from ...claims.lite_live import combine
            claims = combine(claims, live["additions"])
            ai = True
        elif state.get("research_ai") or state.get("model_writing"):
            from ...claims import lite_ai
            if lite_ai.writing_key(state):
                try:
                    claims = lite_ai.enhance(state, view, claims,
                                             feedback=state.get("review_feedback", ""))
                    ai = True
                except Exception as exc:  # 模型写作失败保留确定性底稿，由规则核验继续约束
                    print(f"[n2-lite] 模型扩写失败，保留确定性底稿: {exc}")
    else:
        from ...claims import lite_ai
        if lite_ai.writing_key(state):
            try:
                claims = lite_ai.enhance(state, view, claims,
                                         feedback=state.get("review_feedback", ""))
                ai = True
            except Exception as exc:
                print(f"[n2-lite] 模型扩写失败，保留确定性底稿: {exc}")
    return {
        "claims": _renumber(claims),
        "claims_gap": [],
        "claims_autofixed": [],
        "llm_used": ai,
        "review_feedback": "",
        "review_targets": [],
    }


def n2_build_claims(state: ReportState) -> dict:
    from ...report_spec import REPORT_EDITION_LITE, normalize_edition

    if normalize_edition(state.get("report_edition")) == REPORT_EDITION_LITE:
        return _n2_lite(state)
    if state.get("local_simulation"):
        from ...claims.futures_demo import purchase_claims
        from ..state import get_view
        from ...claims.comparison import TYPE, claims as multi_claims
        build = multi_claims if state.get("report_type") == TYPE else purchase_claims
        from ...claims.research import enabled
        view = get_view(state)
        claims = build(view)
        disclaimer = _disclaimer_claim()
        if enabled(view):
            disclaimer["section"] = "S12.2"
        from ..state import live_record
        live = live_record(state)
        ai = bool(state.get("research_ai") or live)
        if live:
            from ...claims.live import combine
            claims = combine(claims,live["additions"])
        elif state.get("research_ai"):
            from ...claims.research_ai import enhance
            claims = enhance(state, view, claims, build_claims_with_llm)
        elif state.get("model_writing") and enabled(view):
            from ...claims.research_ai import enhance, writing_key
            if writing_key(state):
                claims = enhance(state, view, claims, build_claims_with_llm)
                ai = True
        claims.append(disclaimer)
        return {"claims": _renumber(claims), "llm_used": ai, "claims_gap": [],
                "review_feedback": "", "review_targets": []}
    from ..state import model_calls_allowed

    if not model_calls_allowed(state):
        claims = _stub_claims()
        return {
            "claims": _renumber(claims),
            "llm_used": False,
            "claims_gap": [],
            "claims_autofixed": [],
            "review_feedback": "",
            "review_targets": [],
            "budget_exceeded": False,
        }
    writing_guide = state.get("writing_guide", {})
    feedback = state.get("review_feedback", "")
    targets = state.get("review_targets") or []
    previous = state.get("claims") or []
    claims = build_claims_with_llm(
        writing_guide,
        feedback=feedback,
        targets=targets,
        previous=previous,
        task_id=state.get("task_id", ""),
    )
    llm_used = bool(claims)
    if not claims:
        claims = _stub_claims()  # 降级：确定性桩（记 trace）
    else:
        # LLM 不生成免责声明：过滤后用固定模板（合规红线）
        claims = [c for c in claims if c.get("claim_type") != "DISCLAIMER"]
        claims.append(_disclaimer_claim())

    claims = _renumber(claims)
    # 反馈/目标用完即清，避免影响后续轮次
    return {
        "claims": claims,
        "review_feedback": "",
        "review_targets": [],
        "claims_gap": list(LAST_MISSING_CHAPTERS),
        "claims_autofixed": list(LAST_AUTOFIXES),
        "llm_used": llm_used,
        "budget_exceeded": bool(LAST_BUDGET_EXCEEDED),
    }
