"""进度模型（v9-P3.5）：状态/节点 → 阶段、百分比、步骤。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from deriv_report.graph.progress import compute_progress


def _task(status: str, **extra) -> dict:
    base = {
        "task_id": "T-PROG",
        "status": status,
        "created_at": datetime.now(timezone.utc) - timedelta(seconds=90),
        "edit_round": 0,
        "report_version": "",
    }
    base.update(extra)
    return base


def test_queued_without_node_is_submit_stage():
    out = compute_progress(_task("QUEUED"), queue_lag=3)
    assert out["stage"]["key"] == "submit"
    assert out["percent"] == 3
    assert "排队" in out["detail"]
    assert out["steps"][0]["state"] == "current"


def test_queued_with_node_is_generating():
    out = compute_progress(_task("QUEUED", progress={"node": "n2_build_claims"}))
    assert out["stage"]["key"] == "generating"
    assert out["node_label"] == "生成研究主张"
    assert 0 < out["percent"] < 100


def test_long_node_shows_next_step():
    """stream updates 只在节点结束后上报：N1 完成后应显示正在做 N2。"""
    out = compute_progress(_task("QUEUED", progress={"node": "n1_plan_structure"}))
    assert "生成研究主张" in out["detail"]
    assert out["percent"] >= 20


def test_node_progress_increases():
    a = compute_progress(_task("QUEUED", progress={"node": "n1_plan_structure"}))["percent"]
    b = compute_progress(_task("QUEUED", progress={"node": "n3_debate"}))["percent"]
    c = compute_progress(_task("QUEUED", progress={"node": "n7a_typeset"}))["percent"]
    assert a < b < c


def test_report_ready_is_review_stage():
    out = compute_progress(_task("REPORT_READY", edit_round=2))
    assert out["stage"]["key"] == "review"
    assert "待审核" in out["detail"]
    assert out["steps"][2]["state"] == "current"


def test_final_is_done():
    out = compute_progress(_task("FINAL", report_version="1.0.0"))
    assert out["stage"]["key"] == "done"
    assert out["percent"] == 100
    assert out["steps"][-1]["state"] == "done"


def test_failure_marks_stage_failed():
    out = compute_progress(_task("SYSTEM_ERROR", outcome="SYSTEM_ERROR", progress={"node": "n2_build_claims"}))
    assert out["stage"]["key"] == "generating"
    assert any(s["state"] == "failed" for s in out["steps"])
    assert "失败" in out["detail"]


def test_publish_blocked_explains_blocking():
    out = compute_progress(_task("PUBLISH_BLOCKED"), blocking=2)
    assert out["stage"]["key"] == "review"
    assert "阻断" in out["detail"]


def test_revoked_is_done_with_note():
    out = compute_progress(_task("REVOKED", revoked_by="张三"))
    assert out["stage"]["key"] == "done"
    assert "撤销" in out["detail"]


def test_worker_alive_flag_passthrough():
    out = compute_progress(_task("QUEUED"), worker_alive=False)
    assert out["worker_alive"] is False
    assert out["elapsed_seconds"] and out["elapsed_text"]
