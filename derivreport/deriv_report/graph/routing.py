"""条件边路由（v6 · P6：四态门禁 + 编辑回路）。"""

from __future__ import annotations

from .state import ReportState

END = "__end__"
MAX_EDIT_ROUNDS = 3


def route_after_n0(state: ReportState) -> str:
    """N0：非 SUCCESS → 早退。"""
    if state.get("outcome") and state["outcome"] != "SUCCESS":
        return END
    return "n1_plan_structure"


def route_after_n5(state: ReportState) -> str:
    """N5：缺章（补跑后仍缺失）直接终止；其余交审核门禁把关。"""
    if state.get("gap_codes") and "CHAPTER_MISSING" in (state.get("gap_codes") or []):
        return END
    return "n6_finalize"


def route_after_review(state: ReportState) -> str:
    """四态门禁：approve / edit / reject / abort。

    编辑不再受"轮次上限"降级：旧逻辑在 edit_round>=3 时把 edit 偷偷改成
    整篇重新生成，导致人工修改被丢弃（v9.1 修复）。编辑本身不花 LLM，
    没有理由静默降级；真需要限制时应显式报错，而不是换个动作。
    """
    decision = state.get("review_decision") or "reject"

    return {
        "approve": "n8_publish",
        "edit": "n7b_apply_edit",
        "reject": "n2_build_claims",
        "abort": END,
    }.get(decision, "n2_build_claims")


def route_after_edit(state: ReportState) -> str:
    """编辑守卫（v9-P1）：通过与否都回审核门禁。

    排版改为按需（`POST /draft/preview` → worker preview 消息），
    保存不再自动重排 PDF，避免"每改一个字就整篇重排"。
    """
    return "review_gate"
