"""LangGraph StateGraph 装配（P6：N0–N8 + 四态门禁 + 编辑回路）。

DEC-1：图即状态机，所有阶段流转只由边表达。
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from .nodes import (
    n0_receive_validate,
    n1_plan_structure,
    n2_build_claims,
    n3_debate,
    n4_render,
    n5_verify,
    n6_finalize,
    n7a_typeset,
    n7b_apply_edit,
    n8_publish,
    review_gate,
)
from .routing import END as EARLY_EXIT
from .routing import route_after_edit, route_after_n0, route_after_review
from .state import ReportState


def build_graph() -> StateGraph:
    g = StateGraph(ReportState)

    g.add_node("n0_receive_validate", n0_receive_validate)
    g.add_node("n1_plan_structure", n1_plan_structure)
    g.add_node("n2_build_claims", n2_build_claims)
    g.add_node("n3_debate", n3_debate)
    g.add_node("n4_render", n4_render)
    g.add_node("n5_verify", n5_verify)
    g.add_node("n6_finalize", n6_finalize)
    g.add_node("n7a_typeset", n7a_typeset)
    g.add_node("n7b_apply_edit", n7b_apply_edit)
    g.add_node("review_gate", review_gate)
    g.add_node("n8_publish", n8_publish)

    g.add_edge(START, "n0_receive_validate")
    g.add_conditional_edges(
        "n0_receive_validate",
        route_after_n0,
        {"n1_plan_structure": "n1_plan_structure", END: END},
    )
    g.add_edge("n1_plan_structure", "n2_build_claims")
    g.add_edge("n2_build_claims", "n3_debate")
    g.add_edge("n3_debate", "n4_render")
    g.add_edge("n4_render", "n5_verify")
    g.add_edge("n5_verify", "n6_finalize")
    g.add_edge("n6_finalize", "n7a_typeset")
    g.add_edge("n7a_typeset", "review_gate")

    g.add_conditional_edges(
        "review_gate",
        route_after_review,
        {
            "n8_publish": "n8_publish",
            "n7b_apply_edit": "n7b_apply_edit",
            "n2_build_claims": "n2_build_claims",
            END: END,
        },
    )
    g.add_conditional_edges(
        "n7b_apply_edit",
        route_after_edit,
        {"n7a_typeset": "n7a_typeset", "review_gate": "review_gate"},
    )
    g.add_edge("n8_publish", END)

    return g
