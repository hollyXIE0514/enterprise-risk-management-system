"""编辑载荷解析：Mongo 草稿优先，消息 blocks_json 兜底（v9.1 修复静默空跑）。"""

from __future__ import annotations

from worker.main import _resolve_edit_blocks


class _Coll:
    def __init__(self, doc):
        self.doc = doc

    def find_one(self, query):
        return self.doc


class _DB:
    def __init__(self, doc):
        self.doc = doc

    def __getitem__(self, name):
        return _Coll(self.doc)


def test_prefers_mongo_draft():
    db = _DB({"draft_id": "DR-1", "blocks": [{"block_id": "B1"}]})
    assert _resolve_edit_blocks(db, "DR-1", {}) == [{"block_id": "B1"}]


def test_falls_back_to_blocks_json():
    db = _DB(None)
    fields = {"blocks_json": '[{"block_id": "B2"}]'}
    assert _resolve_edit_blocks(db, "DR-missing", fields) == [{"block_id": "B2"}]


def test_returns_none_when_nothing_available():
    assert _resolve_edit_blocks(_DB(None), "DR-x", {}) is None
    assert _resolve_edit_blocks(_DB(None), None, {"blocks_json": "not-json"}) is None
