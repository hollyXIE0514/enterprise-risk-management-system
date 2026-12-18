"""图测试：N0→N7 + 审核 interrupt（approve/reject）+ 逆向包早退。"""

from pathlib import Path

from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from deriv_report.graph.build import build_graph
from deriv_report.graph.state import get_view

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "tests" / "fixtures" / "real_based"
REVERSE = ROOT / "data" / "reverse"


def _app():
    return build_graph().compile(checkpointer=MemorySaver())


def _invoke(case_path, deriv_path, task_id="TASK-GRAPH-TEST"):
    return _app().invoke(
        {
            "task_id": task_id,
            "report_type": "HEDGE_STRATEGY_EVAL",
            "input_refs": {"case_bundle_path": str(case_path), "derivative_bundle_path": str(deriv_path)},
        },
        config={"configurable": {"thread_id": task_id}},
    )


def test_graph_runs_end_to_end():
    result = _invoke(GOLDEN / "case_bundle_v3.0.json", GOLDEN / "derivative_bundle_v3.0.json")
    assert result["outcome"] == "SUCCESS"
    view = get_view(result)
    assert view.company_profile.company_name == "湖南裕能新能源电池材料股份有限公司"
    assert view.risk_paths[0].exposure_direction.value == "INPUT_COST"


def test_graph_early_exit_on_contract_violation():
    result = _invoke(REVERSE / "RV-08_schema_version.json", GOLDEN / "derivative_bundle_v3.0.json")
    assert result["outcome"] == "CONTRACT_VIOLATION"
    assert "logical_view" not in result


def test_graph_review_interrupt_and_approve():
    """审核闭环：N0→N7a 挂起（草稿）→ approve → N8 出正式版（PDF/A-2b + 签批页）。"""
    app = _app()
    config = {"configurable": {"thread_id": "TASK-REVIEW"}}
    inp = {
        "task_id": "TASK-REVIEW",
        "report_type": "HEDGE_STRATEGY_EVAL",
        "input_refs": {
            "case_bundle_path": str(GOLDEN / "case_bundle_v3.0.json"),
            "derivative_bundle_path": str(GOLDEN / "derivative_bundle_v3.0.json"),
        },
    }

    draft = app.invoke(inp, config=config)
    assert draft["outcome"] == "SUCCESS"
    assert draft["result"] is not None
    assert "review_decision" not in draft        # 未审核
    assert "output_paths" not in draft           # N8 未跑
    assert draft.get("draft_pdf")                # N7a 已出草稿

    final = app.invoke(Command(resume={"decision": "approve", "reviewer": "张三"}), config=config)
    assert final["review_decision"] == "approve"
    assert final["output_paths"]["pdf"]          # N8 已出正式件
    assert final["signature"]["pdf_sha256"]


def test_graph_review_reject_revalidates():
    """reject → REVALIDATE（重跑 N5 → 再次挂起，不出正式版）。"""
    app = _app()
    config = {"configurable": {"thread_id": "TASK-REJECT"}}
    inp = {
        "task_id": "TASK-REJECT",
        "report_type": "HEDGE_STRATEGY_EVAL",
        "input_refs": {
            "case_bundle_path": str(GOLDEN / "case_bundle_v3.0.json"),
            "derivative_bundle_path": str(GOLDEN / "derivative_bundle_v3.0.json"),
        },
    }

    app.invoke(inp, config=config)
    result = app.invoke(Command(resume="reject"), config=config)
    assert result["review_decision"] == "reject"  # 保留上次决定
    assert "output_paths" not in result           # 未出正式版
