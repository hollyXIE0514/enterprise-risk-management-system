"""编辑生命周期：自动保存快照 / 历史 / 撤回 / 预览入队（v9-P1）。"""

from __future__ import annotations

import importlib

from fastapi.testclient import TestClient

import api.main as api_main
from _auth import auth_header
from api.main import app
from deriv_report.store.mongo import get_db

api_edit = importlib.import_module("api.main")
client = TestClient(app, headers=auth_header(name="alice"))
TASK = "T-LIFECYCLE"


def _seed() -> None:
    from deriv_report.store.redis import get_stream_client

    get_stream_client().delete(f"dr:lock:task:{TASK}")
    get_db()["dr_tasks"].delete_many({"task_id": TASK})
    get_db()["dr_edit_snapshots"].delete_many({"task_id": TASK})
    get_db()["dr_tasks"].insert_one(
        {
            "task_id": TASK,
            "status": "REPORT_READY",
            "edit_revision": "rev-1",
            "edit_round": 0,
            "doc_model": {"blocks": []},
        }
    )


def _lock() -> None:
    assert client.post(f"/api/tasks/{TASK}/lock").status_code == 200


def test_autosave_writes_snapshot_without_graph(monkeypatch):
    called = {"edit": 0}
    monkeypatch.setattr(api_edit, "enqueue_edit", lambda *a, **k: called.__setitem__("edit", called["edit"] + 1))
    _seed()
    _lock()

    blocks = [{"block_id": "B1", "type": "paragraph", "segments": [{"t": "text", "v": "改一句"}]}]
    resp = client.put(f"/api/tasks/{TASK}/draft/autosave", json={"blocks": blocks})
    assert resp.status_code == 200
    revision = resp.json()["autosave_revision"]
    assert revision

    assert called["edit"] == 0, "autosave 不得触发编辑入队"
    snaps = list(get_db()["dr_edit_snapshots"].find({"task_id": TASK}))
    assert len(snaps) == 1 and snaps[0]["revision"] == revision
    task = get_db()["dr_tasks"].find_one({"task_id": TASK})
    assert task["autosave_revision"] == revision


def test_autosave_requires_lock():
    _seed()
    before = len(list(get_db()["dr_edit_snapshots"].find({"task_id": TASK})))
    resp = client.put(f"/api/tasks/{TASK}/draft/autosave", json={"blocks": []})
    assert resp.status_code == 409
    after = len(list(get_db()["dr_edit_snapshots"].find({"task_id": TASK})))
    assert after == before


def test_history_list_and_detail():
    _seed()
    _lock()
    blocks = [{"block_id": "B1", "type": "paragraph", "segments": [{"t": "text", "v": "版本甲"}]}]
    rev = client.put(f"/api/tasks/{TASK}/draft/autosave", json={"blocks": blocks}).json()[
        "autosave_revision"
    ]

    listed = client.get(f"/api/tasks/{TASK}/draft/history").json()["snapshots"]
    assert listed and listed[0]["revision"] == rev
    assert "blocks" not in listed[0], "列表不返回大字段"

    detail = client.get(f"/api/tasks/{TASK}/draft/history/{rev}").json()
    assert detail["blocks"] == blocks


def test_history_detail_404():
    _seed()
    assert client.get(f"/api/tasks/{TASK}/draft/history/nope").status_code == 404


def test_preview_without_doc_model_409():
    _seed()
    get_db()["dr_tasks"].update_one({"task_id": TASK}, {"$set": {"doc_model": None}})
    resp = client.post(f"/api/tasks/{TASK}/draft/preview")
    assert resp.status_code == 409
