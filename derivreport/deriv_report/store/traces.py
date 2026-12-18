"""store/traces.py：节点留痕（dr_traces）。

用途：把不适合进报告的运行记录（辩论过程等）落到独立的 trace 集合，
供核查中心/运维排查使用。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from .indexes import COLLECTIONS
from .mongo import get_db


def save_node_trace(
    task_id: str,
    node: str,
    payload: dict[str, Any],
    *,
    worker_id: str = "",
    started_at: Optional[datetime] = None,
) -> None:
    """写一条节点 trace（失败不抛出：留痕不能拖垮主流程）。"""
    try:
        get_db()[COLLECTIONS["traces"]].insert_one(
            {
                "task_id": task_id,
                "node": node,
                "worker_id": worker_id,
                "started_at": started_at or datetime.now(timezone.utc),
                "finished_at": datetime.now(timezone.utc),
                "payload": payload,
            }
        )
    except Exception:
        pass


def list_node_traces(task_id: str, node: Optional[str] = None) -> list[dict]:
    query: dict[str, Any] = {"task_id": task_id}
    if node:
        query["node"] = node
    docs = list(get_db()[COLLECTIONS["traces"]].find(query).sort("started_at", 1))
    for doc in docs:
        doc.pop("_id", None)
    return docs
