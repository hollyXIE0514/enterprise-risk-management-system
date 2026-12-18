"""P4：编辑台 API 全链路（锁 → 提交编辑 → 守卫 → 重排 → 拒绝路径）。"""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from api.main import app
from deriv_report.store.mongo import get_db
from deriv_report.store.redis import get_checkpointer, get_stream_client
from worker.main import GROUP_TMPL, HIGH_STREAM_TMPL, STREAM_TMPL, _process

from _auth import auth_header

client = TestClient(app, headers=auth_header(name="alice"))
# 唯一 task_id：避免 Redis checkpoint 里同名 thread 的旧中断状态干扰
TASK = f"TASK-EDIT-API-{uuid4().hex[:6]}"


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
            pass


def _consume_one():
    group = GROUP_TMPL.format(mode="live")
    consumer = "edit-api-consumer"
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
        return fields.get("type")
    return None


def _submit_task():
    db = get_db()
    db["dr_tasks"].delete_many({"task_id": TASK})
    db["dr_reports"].delete_many({"task_id": TASK})
    db["dr_edit_history"].delete_many({"task_id": TASK})
    db["dr_edit_drafts"].delete_many({"task_id": TASK})
    get_stream_client().delete(f"dr:lock:task:{TASK}", f"dr:lease:task:{TASK}")  # 清残留租约/编辑锁
    _reset_stream()

    resp = client.post(
        "/api/tasks",
        json={
            "task_id": TASK,
            "case_bundle_path": "tests/fixtures/real_based/case_bundle_v3.0.json",
            "derivative_bundle_path": "tests/fixtures/real_based/derivative_bundle_v3.0.json",
        },
    )
    assert resp.json()["status"] == "QUEUED"
    _consume_one()


def _paragraph(blocks: list[dict]) -> dict:
    return next(b for b in blocks if b["type"] == "paragraph" and b.get("claim_id"))


def test_edit_round_trip():
    _submit_task()

    # 1) 草稿可读：带 doc_model / revision / 页码映射
    draft = client.get(f"/api/tasks/{TASK}/draft").json()
    assert draft["status"] == "REPORT_READY"
    assert draft["doc_model"]["blocks"]
    assert draft["revision"]
    assert draft["page_map"], "应带块→页码映射"
    assert draft["editable"] is False, "未加锁时不可编辑"

    # 2) 加锁
    assert client.post(f"/api/tasks/{TASK}/lock", params={"owner": "alice"}).status_code == 200
    draft = client.get(f"/api/tasks/{TASK}/draft").json()
    assert draft["lock_owner"] == "alice"
    assert draft["editable"] is True

    # 3) 非持有者提交 → 409
    blocked = client.put(
        f"/api/tasks/{TASK}/draft",
        json={"owner": "bob", "base_revision": draft["revision"], "blocks": draft["doc_model"]["blocks"]},
        headers=auth_header(name="bob"),
    )
    assert blocked.status_code == 409

    # 4) 正常编辑：改一段正文
    blocks = draft["doc_model"]["blocks"]
    para = _paragraph(blocks)
    para["segments"] = [{"t": "text", "v": "本期覆盖水平保持稳定，具体数值见关键指标表。"}]

    accepted = client.put(
        f"/api/tasks/{TASK}/draft",
        json={"owner": "alice", "base_revision": draft["revision"], "blocks": blocks},
    )
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "EDIT_QUEUED"

    assert _consume_one() in ("edit", "resume")
    after = client.get(f"/api/tasks/{TASK}/draft").json()
    assert after["revision"] != draft["revision"], "编辑后 revision 必须变化"
    assert after["edit_round"] == 1
    assert after["status"] == "REPORT_READY"

    report = client.get(f"/api/tasks/{TASK}/edit-report").json()["edit_report"]
    assert report["ok"] is True, report

    # 5) 违规编辑：手写数字 → E01 拦截，旧稿保留
    bad_blocks = after["doc_model"]["blocks"]
    _paragraph(bad_blocks)["segments"] = [{"t": "text", "v": "覆盖率提升至 52.3%。"}]

    client.put(
        f"/api/tasks/{TASK}/draft",
        json={"owner": "alice", "base_revision": after["revision"], "blocks": bad_blocks},
    )
    assert _consume_one() in ("edit", "resume")

    rejected = client.get(f"/api/tasks/{TASK}/draft").json()
    assert rejected["revision"] == after["revision"], "守卫未通过不得改动当前稿"
    assert rejected["status"] == "EDIT_REJECTED"

    report = client.get(f"/api/tasks/{TASK}/edit-report").json()["edit_report"]
    assert report["ok"] is False
    assert any(f["rule"] == "E01" for f in report["findings"])

    # 6) 释放锁
    assert client.delete(f"/api/tasks/{TASK}/lock", params={"owner": "alice"}).json()["released"] is True
    assert client.get(f"/api/tasks/{TASK}/draft").json()["editable"] is False


def test_preview_returns_html():
    resp = client.get(f"/api/tasks/{TASK}/preview")
    assert resp.status_code == 200
    assert "data-block-id" in resp.text
    assert 'class="chip"' in resp.text
