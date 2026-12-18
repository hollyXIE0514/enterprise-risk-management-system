"""M2/M4 worker/checkpoint 测试：断点续跑 + 两阶段审核 + 租约防重。"""

import uuid
from pathlib import Path

from langgraph.types import Command

from deriv_report.graph.build import build_graph
from deriv_report.store.mongo import get_db
from deriv_report.store.redis import get_checkpointer, get_redis, get_stream_client
from worker.main import (
    GROUP_TMPL,
    HIGH_STREAM_TMPL,
    STREAM_TMPL,
    _process,
    enqueue_resume,
    enqueue_task,
)

ROOT = Path(__file__).resolve().parents[2]
CASE = str(ROOT / "tests" / "fixtures" / "real_based" / "case_bundle_v3.0.json")
DERIV = str(ROOT / "tests" / "fixtures" / "real_based" / "derivative_bundle_v3.0.json")


def _tid() -> str:
    return f"T-{uuid.uuid4().hex[:10]}"


def _input(task_id: str) -> dict:
    return {
        "task_id": task_id,
        "report_type": "HEDGE_STRATEGY_EVAL",
        "input_refs": {"case_bundle_path": CASE, "derivative_bundle_path": DERIV},
    }


def test_checkpoint_written():
    tid = _tid()
    cp = get_checkpointer()
    app = build_graph().compile(checkpointer=cp)
    r = app.invoke(_input(tid), config={"configurable": {"thread_id": tid}})
    assert r["outcome"] == "SUCCESS"
    rds = get_redis()
    keys = [k.decode() for k in rds.keys("checkpoint*")]
    assert any(tid in k for k in keys)


def test_crash_resume_no_rerun():
    """模拟崩溃：跑到 N5 前中断，续跑 N0-N4 不重跑（claims 不翻倍）。"""
    tid = _tid()
    cp = get_checkpointer()
    app = build_graph().compile(checkpointer=cp, interrupt_before=["n5_verify"])
    config = {"configurable": {"thread_id": tid}}

    s1 = app.invoke(_input(tid), config=config)
    assert len(s1["claims"]) == 6
    assert len(s1["sections"]) == 6
    assert "result" not in s1

    s2 = app.invoke(None, config=config)
    assert len(s2["claims"]) == 6      # 未重复追加
    assert len(s2["sections"]) == 6    # N4 未重跑
    assert s2["result"] is not None    # N6 已组装（挂起在审核）

    s3 = app.invoke(Command(resume={"decision": "approve", "reviewer": "张三"}), config=config)
    assert s3["output_paths"]["pdf"]        # N8 已发布
    assert s3["signature"]["pdf_sha256"]


def test_worker_submit_and_resume():
    """两阶段：submit 出草稿（REPORT_READY）→ resume(approve) 出正式版（FINAL）。"""
    mode = "live"
    stream = STREAM_TMPL.format(mode=mode)
    high_stream = HIGH_STREAM_TMPL.format(mode=mode)
    group = GROUP_TMPL.format(mode=mode)
    consumer = "test-consumer"
    tid = _tid()

    r = get_stream_client()
    for name in (stream, high_stream):
        try:
            r.xtrim(name, maxlen=0, approximate=False)
            r.xgroup_destroy(name, group)  # 清理旧消费组，避免跨测试污染
        except Exception:
            pass  # stream/group 不存在（首个测试）
        try:
            r.xgroup_create(name, group, id="0", mkstream=True)
        except Exception:
            pass

    cp = get_checkpointer()
    db = get_db()

    # submit → 草稿（normal 队列）
    enqueue_task({"task_id": tid, "case_bundle_path": CASE, "derivative_bundle_path": DERIV}, mode=mode)
    msgs = r.xreadgroup(group, consumer, {stream: ">"}, count=1)
    mid, fields = msgs[0][1][0]
    _process(r, db, cp, stream, group, consumer, mid, fields)
    doc = db["dr_tasks"].find_one({"task_id": tid})
    assert doc is not None and doc["status"] == "REPORT_READY"

    # resume approve → 正式版（high 队列）
    enqueue_resume(tid, "approve", mode=mode, reviewer="张三")
    msgs = r.xreadgroup(group, consumer, {high_stream: ">"}, count=1)
    mid, fields = msgs[0][1][0]
    _process(r, db, cp, high_stream, group, consumer, mid, fields)
    doc = db["dr_tasks"].find_one({"task_id": tid})
    assert doc["status"] == "FINAL"
    assert doc["output_paths"]["pdf"]
    assert doc["signature"]["pdf_sha256"]


def test_lease_prevents_duplicate_processing():
    """多 worker 防重：租约 SET NX 只允许一个 worker 持锁。"""
    r = get_stream_client()
    lock_key = "dr:lease:task:TEST-LEASE"
    r.delete(lock_key)
    assert r.set(lock_key, "worker-1", nx=True, px=300000)
    assert not r.set(lock_key, "worker-2", nx=True, px=300000)
    r.delete(lock_key)
