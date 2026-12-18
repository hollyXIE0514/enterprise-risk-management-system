"""store/feedback.py：审核反馈沉淀（v8-F）。

每次审核（approve / reject / force_release）写一条反馈记录，
供 `scripts/build_eval_set.py` 导出评测集、`scripts/eval_prompts.py` 对比 prompt 迭代。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from .indexes import COLLECTIONS
from .mongo import get_db


def record(
    task_id: str,
    decision: str,
    *,
    version: str = "",
    reviewer: str = "",
    feedback: str = "",
    targets: Optional[list[str]] = None,
    claim_ids: Optional[list[str]] = None,
) -> None:
    try:
        get_db()[COLLECTIONS["feedback"]].insert_one(
            {
                "task_id": task_id,
                "decision": decision,
                "version": version,
                "reviewer": reviewer,
                "feedback": feedback,
                "targets": list(targets or []),
                "claim_ids": list(claim_ids or []),
                "at": datetime.now(timezone.utc),
            }
        )
    except Exception:
        pass


def list_feedback(task_id: Optional[str] = None, limit: int = 200) -> list[dict]:
    query = {"task_id": task_id} if task_id else {}
    docs = list(get_db()[COLLECTIONS["feedback"]].find(query).sort("at", -1).limit(limit))
    for doc in docs:
        doc.pop("_id", None)
        if isinstance(doc.get("at"), datetime):
            doc["at"] = doc["at"].isoformat()
    return docs
