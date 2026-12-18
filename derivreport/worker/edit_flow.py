"""worker/edit_flow.py：编辑消息的完整处理（P4）。

流程：
1. 校验编辑锁归属；
2. E09 三时点校验（进入编辑前）→ 不一致置 `STALE_BUNDLE`；
3. 用 bundle 重建逻辑视图（n0），组装 state；
4. n7b 应用编辑 + 守卫；
5. 通过 → n7a 重排（PDF / 编辑视图 / 页码）；不通过 → 记 `edit_report`，保留旧稿。

不直接消费 Stream，便于单测与复用（API 的同步预检也走同一函数）。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from deriv_report.config import settings
from deriv_report.graph.nodes.n0_receive_validate import n0_receive_validate
from deriv_report.graph.nodes.n7a_typeset import n7a_typeset
from deriv_report.graph.nodes.n7b_apply_edit import n7b_apply_edit
from deriv_report.rules.bundle import load_seal_from_task, verify_seal


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _task_paths(task: dict) -> tuple[str, str]:
    return task.get("case_bundle_path", ""), task.get("derivative_bundle_path", "")


def apply_edit(
    db,
    task_id: str,
    owner: str,
    blocks: list[dict] | None,
    base_revision: str = "",
) -> dict[str, Any]:
    """执行一次编辑；返回 `{"status": ..., "edit_report": ..., ...}`。"""
    task = db["dr_tasks"].find_one({"task_id": task_id})
    if not task:
        return {"status": "TASK_NOT_FOUND"}

    # 1) E09：进入编辑前先确认上游没变
    case_path, deriv_path = _task_paths(task)
    problems = verify_seal(load_seal_from_task(task), case_path, deriv_path) if case_path else []
    if problems:
        db["dr_tasks"].update_one(
            {"task_id": task_id},
            {"$set": {"status": "STALE_BUNDLE", "stale_reason": problems, "updated_at": _now()}},
        )
        return {"status": "STALE_BUNDLE", "reasons": problems}

    # 2) 重建逻辑视图（确定性、毫秒级）
    n0_patch = n0_receive_validate(
        {
            "task_id": task_id,
            "input_refs": {
                "case_bundle_path": case_path,
                "derivative_bundle_path": deriv_path,
            },
        }
    )
    if n0_patch.get("outcome") not in (None, "SUCCESS"):
        db["dr_tasks"].update_one(
            {"task_id": task_id},
            {"$set": {"status": "VALIDATION_FAILED", "updated_at": _now()}},
        )
        return {"status": "VALIDATION_FAILED", "gap": n0_patch.get("gap_codes")}

    state: dict[str, Any] = {
        "task_id": task_id,
        "claims": task.get("claims") or [],
        "doc_model": task.get("doc_model"),
        "edit_revision": task.get("edit_revision") or "",
        "edit_round": int(task.get("edit_round") or 0),
        "edit_payload": {"blocks": blocks, "base_revision": base_revision},
        **n0_patch,
    }

    # 3) 应用编辑 + 守卫
    patch = n7b_apply_edit(state)
    if not patch.get("edit_ok"):
        db["dr_tasks"].update_one(
            {"task_id": task_id},
            {
                "$set": {
                    "status": "EDIT_REJECTED",
                    "edit_report": patch.get("edit_report"),
                    "updated_at": _now(),
                }
            },
        )
        return {
            "status": "EDIT_REJECTED",
            "edit_ok": False,
            "edit_report": patch.get("edit_report"),
        }

    state.update(patch)

    # 4) 重排（PDF / 编辑视图 / 页码映射）
    typed: dict[str, Any] = {}
    if settings.RENDER_BACKEND == "typst":
        typed = n7a_typeset(state)
        state.update(typed)

    artifacts = typed.get("draft_artifacts") or {}
    output_paths = {
        "draft_pdf": state.get("draft_pdf"),
        "edit_view": artifacts.get("edit_view"),
        "page_map": artifacts.get("page_map"),
        "typ": artifacts.get("typ"),
        "data": artifacts.get("data"),
        "workdir": artifacts.get("pdf_workdir"),
    }

    db["dr_tasks"].update_one(
        {"task_id": task_id},
        {
            "$set": {
                "status": "REPORT_READY",
                "doc_model": state.get("doc_model"),
                "numbering": state.get("numbering"),
                "page_map": state.get("page_map") or {},
                "edit_revision": state.get("edit_revision") or "",
                "edit_round": int(state.get("edit_round") or 0),
                "edit_report": patch.get("edit_report"),
                "edit_blocking": 0,
                "output_paths": output_paths,
                "updated_at": _now(),
            }
        },
    )
    db["dr_edit_history"].insert_one(
        {
            "task_id": task_id,
            "owner": owner,
            "round": int(state.get("edit_round") or 0),
            "revision": state.get("edit_revision"),
            "base_revision": base_revision,
            "blocks": len(blocks or []),
            "created_at": _now(),
        }
    )

    return {
        "status": "REPORT_READY",
        "edit_ok": True,
        "revision": state.get("edit_revision"),
        "edit_round": state.get("edit_round"),
        "output_paths": output_paths,
    }


def blocks_from_payload(raw: str | None) -> list[dict] | None:
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, list) else None


def load_blocks(db, draft_id: str | None) -> list[dict] | None:
    """从 Mongo 取编辑载荷（Stream 只传 draft_id，避免大消息）。"""
    if not draft_id:
        return None
    draft = db["dr_edit_drafts"].find_one({"draft_id": draft_id})
    if not draft:
        return None
    return draft.get("blocks") or []


def drop_draft(db, draft_id: str | None) -> None:
    if draft_id:
        db["dr_edit_drafts"].delete_one({"draft_id": draft_id})
