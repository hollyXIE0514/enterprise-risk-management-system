"""store/edit_snapshots.py：编辑自动保存快照（v9-P1）。

每次 autosave 写一条快照，供"撤回"使用；不触发图、不排版、不生成 PDF。
"""

from __future__ import annotations

from datetime import datetime, timezone

from .indexes import COLLECTIONS
from .mongo import get_db


def _coll():
    return get_db()[COLLECTIONS["edit_snapshots"]]


def save_snapshot(
    task_id: str,
    revision: str,
    blocks: list[dict],
    *,
    actor: str = "",
    keep: int = 50,
) -> None:
    """写入快照，并裁剪到最近 keep 条。"""
    _coll().insert_one(
        {
            "task_id": task_id,
            "revision": revision,
            "blocks": blocks,
            "actor": actor,
            "at": datetime.now(timezone.utc),
        }
    )
    extra = list(
        _coll()
        .find({"task_id": task_id}, {"_id": 1})
        .sort("at", -1)
        .skip(keep)
    )
    if extra:
        _coll().delete_many({"_id": {"$in": [doc["_id"] for doc in extra]}})


def list_snapshots(task_id: str, limit: int = 50) -> list[dict]:
    docs = list(
        _coll()
        .find({"task_id": task_id}, {"_id": 0, "blocks": 0})
        .sort("at", -1)
        .limit(limit)
    )
    for doc in docs:
        if isinstance(doc.get("at"), datetime):
            doc["at"] = doc["at"].isoformat()
    return docs


def get_snapshot(task_id: str, revision: str) -> dict | None:
    doc = _coll().find_one({"task_id": task_id, "revision": revision}, {"_id": 0})
    if doc and isinstance(doc.get("at"), datetime):
        doc["at"] = doc["at"].isoformat()
    return doc
