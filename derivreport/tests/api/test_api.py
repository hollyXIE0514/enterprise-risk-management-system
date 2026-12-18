"""API 冒烟测试：提交→草稿→审核→正式版 全链路。"""

from uuid import uuid4

from fastapi.testclient import TestClient

from api.main import app
from deriv_report.store.mongo import get_db
from deriv_report.store.redis import get_checkpointer, get_stream_client
from worker.main import GROUP_TMPL, HIGH_STREAM_TMPL, STREAM_TMPL, _process

from _auth import DEFAULT_HEADERS

client = TestClient(app, headers=DEFAULT_HEADERS)
# 唯一 task_id：避免 Redis checkpoint 里同名 thread 的旧中断状态干扰
TASK_MAIN = f"TASK-API-{uuid4().hex[:6]}"
TASK_REVERSE = f"TASK-API-REV-{uuid4().hex[:6]}"


def _streams():
    return [
        HIGH_STREAM_TMPL.format(mode="live"),
        STREAM_TMPL.format(mode="live"),
    ]


def _reset_stream():
    group = GROUP_TMPL.format(mode="live")
    r = get_stream_client()
    for stream in _streams():
        try:
            r.xtrim(stream, maxlen=0, approximate=False)
            r.xgroup_destroy(stream, group)
        except Exception:
            pass  # stream/group 不存在（首个测试）


def _consume_one():
    group = GROUP_TMPL.format(mode="live")
    consumer = "api-test-consumer"
    r = get_stream_client()
    for stream in _streams():
        try:
            r.xgroup_create(stream, group, id="0", mkstream=True)
        except Exception:
            pass
        msgs = r.xreadgroup(group, consumer, {stream: ">"}, count=1)
        if not msgs:
            continue
        _, entries = msgs[0]
        mid, fields = entries[0]
    _process(r, get_db(), get_checkpointer(), stream, group, consumer, mid, fields)


def test_submit_review_approve_report():
    db = get_db()
    db["dr_tasks"].delete_many({"task_id": TASK_MAIN})
    db["dr_reports"].delete_many({"task_id": TASK_MAIN})
    get_stream_client().delete(f"dr:lock:task:{TASK_MAIN}", f"dr:lease:task:{TASK_MAIN}")
    _reset_stream()

    # 提交 → 草稿
    r = client.post(
        "/api/tasks",
        json={
            "task_id": TASK_MAIN,
            "case_bundle_path": "tests/fixtures/real_based/case_bundle_v3.0.json",
            "derivative_bundle_path": "tests/fixtures/real_based/derivative_bundle_v3.0.json",
        },
    )
    assert r.json()["status"] == "QUEUED"
    _consume_one()
    r = client.get(f"/api/tasks/{TASK_MAIN}")
    assert r.json()["status"] == "REPORT_READY"

    # 审核 approve → resume → 正式版（N8：PDF/A-2b + 签批页）
    client.post(f"/api/tasks/{TASK_MAIN}/review?decision=approve", json={"reviewer": "张三"})
    _consume_one()
    r = client.get(f"/api/tasks/{TASK_MAIN}")
    assert r.json()["status"] == "FINAL"
    assert r.json()["output_paths"]["pdf"]
    assert r.json()["signature"]["pdf_sha256"]
    assert r.json()["signature"]["pdf_standard"] == "a-2b"

    # 报告预览含正确数值
    r3 = client.get(f"/api/tasks/{TASK_MAIN}/report")
    assert "2,280.19" in r3.text

    # 核查空间：正式件落库，报告正文之外可查
    rv = client.get(f"/api/tasks/{TASK_MAIN}/verification")
    assert rv.status_code == 200
    body = rv.json()
    assert body["stage"] == "final"
    assert body["hashes"]["pdf_sha256"]
    assert body["counts"]["chapters"] == 12
    assert body["guard"]["blocking"] == 0

    # 交接包 + 核查单（P7-3）
    paths = client.get(f"/api/tasks/{TASK_MAIN}").json()["output_paths"]
    assert paths.get("audit_package")
    assert paths.get("verify_sheet")
    pkg = client.get(f"/api/tasks/{TASK_MAIN}/audit-package")
    assert pkg.status_code == 200
    assert pkg.json()["package_sha256"]
    sheet = client.get(f"/api/tasks/{TASK_MAIN}/verify-sheet.pdf")
    assert sheet.status_code == 200
    assert sheet.content[:4] == b"%PDF"


def test_submit_creates_queued_record(monkeypatch):
    """提交后立刻可查（QUEUED），不要等 worker 跑完才建文档。"""
    import api.main as api_main

    monkeypatch.setattr(api_main, "enqueue_task", lambda *a, **k: "0-1")
    task_id = f"TASK-UI-{uuid4().hex[:6]}"
    get_db()["dr_tasks"].delete_many({"task_id": task_id})

    resp = client.post(
        "/api/tasks",
        json={
            "task_id": task_id,
            "case_bundle_path": "tests/fixtures/real_based/case_bundle_v3.0.json",
            "derivative_bundle_path": "tests/fixtures/real_based/derivative_bundle_v3.0.json",
        },
    )
    assert resp.status_code == 200
    doc = client.get(f"/api/tasks/{task_id}")
    assert doc.status_code == 200
    assert doc.json()["status"] == "QUEUED"
    assert doc.json()["tenant"] == "u-test"
    get_db()["dr_tasks"].delete_many({"task_id": task_id})


def test_reverse_package_blocked():
    db = get_db()
    db["dr_tasks"].delete_many({"task_id": TASK_REVERSE})
    _reset_stream()

    client.post(
        "/api/tasks",
        json={
            "task_id": TASK_REVERSE,
            "case_bundle_path": "data/reverse/RV-08_schema_version.json",
            "derivative_bundle_path": "tests/fixtures/real_based/derivative_bundle_v3.0.json",
        },
    )
    _consume_one()

    r = client.get(f"/api/tasks/{TASK_REVERSE}")
    assert r.json()["outcome"] == "CONTRACT_VIOLATION"
