"""P6：四态门禁路由测试。"""

from __future__ import annotations

from deriv_report.graph.routing import (
    END,
    MAX_EDIT_ROUNDS,
    route_after_edit,
    route_after_n0,
    route_after_review,
)


def test_approve_goes_to_publish():
    assert route_after_review({"review_decision": "approve"}) == "n8_publish"


def test_edit_goes_to_edit_node():
    assert route_after_review({"review_decision": "edit", "edit_round": 0}) == "n7b_apply_edit"


def test_reject_goes_to_regenerate():
    assert route_after_review({"review_decision": "reject"}) == "n2_build_claims"


def test_abort_ends():
    assert route_after_review({"review_decision": "abort"}) == END


def test_unknown_decision_defaults_to_reject():
    assert route_after_review({}) == "n2_build_claims"
    assert route_after_review({"review_decision": "whatever"}) == "n2_build_claims"


def test_edit_round_no_longer_downgrades_silently():
    """v9.1：编辑轮次再多也必须走 n7b，不能偷偷改成整篇重生成。"""
    for round_no in (0, MAX_EDIT_ROUNDS - 1, MAX_EDIT_ROUNDS, MAX_EDIT_ROUNDS + 5):
        state = {"review_decision": "edit", "edit_round": round_no}
        assert route_after_review(state) == "n7b_apply_edit"


def test_edit_ok_no_longer_typesets_automatically():
    """v9-P1：保存成功不再自动排版，回到审核门禁（预览改为按需）。"""
    assert route_after_edit({"edit_ok": True}) == "review_gate"


def test_edit_failed_routes_back_to_gate():
    assert route_after_edit({"edit_ok": False}) == "review_gate"
    assert route_after_edit({}) == "review_gate"


def test_n0_early_exit():
    assert route_after_n0({"outcome": "SUCCESS"}) == "n1_plan_structure"
    assert route_after_n0({}) == "n1_plan_structure"
    assert route_after_n0({"outcome": "VALIDATION_FAILED"}) == END
