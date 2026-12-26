"""N7b：应用编辑 + 守卫（P4）。

输入（state）：
- `doc_model`：当前文档模型；
- `edit_payload`：`{"blocks": [...], "base_revision": "..."}`；
- `claims` / `logical_view`：用于锚点账本与数据解析。

输出：
- `doc_model` / `numbering`：通过守卫后的新模型（已重排编号）；
- `edit_report` / `edit_ok` / `edit_round` / `edit_revision`。

本节点不碰 Redis/Mongo：锁与持久化由服务层负责，保持节点纯函数。
"""

from __future__ import annotations

import hashlib
import json

from ...contracts.doc_model import Block, DocModel
from ...render.doc_builder import build_doc_model
from ...render.numbering import assign_numbers
from ...render.typst import build_data
from ...rules.edit_guard import check_document, diff_findings
from ..state import ReportState, get_view


def revision_of_payload(payload: dict) -> str:
    """文档模型（dict 或 dump 结果）→ 短 revision，作为乐观锁版本号。"""
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _revision_of(doc: DocModel) -> str:
    return revision_of_payload(doc.model_dump(mode="json"))


def _conflict(reason: str, current: str) -> dict:
    return {
        "edit_ok": False,
        "edit_report": {
            "ok": False,
            "stats": {},
            "blocking": 1,
            "retryable": 0,
            "findings": [
                {
                    "rule": "E00",
                    "level": "BLOCKING",
                    "message": reason,
                    "block_id": None,
                    "claim_id": None,
                    "hint": f"当前 revision={current}，请刷新后重试",
                }
            ],
        },
    }


def n7b_apply_edit(state: ReportState) -> dict:
    view = get_view(state)
    task_id = state.get("task_id") or view.meta.task_id
    report_date = view.market_snapshot.as_of.isoformat()

    # 1) 取当前文档模型（缺失则按 claims 重建，保证节点可独立运行）
    if state.get("doc_model"):
        doc = DocModel.model_validate(state["doc_model"])
    else:
        doc = build_doc_model(
            view,
            state.get("claims") or [],
            task_id=task_id,
            report_date=report_date,
            report_type=state.get("report_type", "HEDGE_STRATEGY_EVAL"),
            report_edition=state.get("report_edition", "detailed"),
        )

    current_revision = state.get("edit_revision") or _revision_of(doc)

    # 2') 基线守卫：记录"编辑前就存在"的问题，之后只对新增违规负责
    from ...report_spec import REPORT_EDITION_LITE, normalize_edition

    is_lite = normalize_edition(state.get("report_edition")) == REPORT_EDITION_LITE

    def _contract_findings(target_doc):
        if not is_lite:
            return []
        from ...lite_facts import contract_mismatches_doc
        from ...rules.edit_guard import Finding

        out = []
        for item in contract_mismatches_doc(view, target_doc):
            out.append(
                Finding(
                    rule="E15",
                    level="BLOCKING",
                    message=f"主推方案与输入合约不一致：{item.get('reason', '')}",
                    block_id=item.get("block_id"),
                    claim_id=item.get("claim_id"),
                    hint="请按实际合约的结构、方向、产品与期间修改正文，或撤回与事实不符的表述",
                )
            )
        return out

    data = build_data(view, report_date=report_date, task_id=task_id)
    baseline = check_document(doc, state.get("claims"), data, publish=False)
    baseline.findings.extend(_contract_findings(doc))

    # 2) 乐观锁：客户端必须基于当前版本提交
    payload = state.get("edit_payload") or {}
    base_revision = payload.get("base_revision")
    if base_revision and base_revision != current_revision:
        return _conflict(
            f"编辑基于旧版本（base={base_revision} / current={current_revision}），已被他人或上游更新覆盖",
            current_revision,
        )

    # 3) 应用新块（若提交了）
    blocks = payload.get("blocks")
    if blocks is not None:
        if not isinstance(blocks, list):
            return _conflict("blocks 必须是数组", current_revision)
        try:
            new_blocks = [Block.model_validate(b) for b in blocks]
        except Exception as exc:  # 结构非法直接拒绝，不进入守卫
            return _conflict(f"块结构非法：{exc}", current_revision)
        doc = doc.model_copy(update={"blocks": new_blocks})

    # 4) 重新编号（删图删表后自动重排，ADR-10）
    numbering = assign_numbers(doc.blocks)
    doc = doc.model_copy(
        update={"numbering": numbering.as_dict(), "notes": list(doc.notes) + numbering.notes}
    )

    # 5) 守卫（编辑期不升级悬空引用）；只对本次编辑新增的问题负责
    guard = check_document(doc, state.get("claims"), data, publish=False)
    guard.findings.extend(_contract_findings(doc))
    effective = diff_findings(baseline, guard)

    patch: dict = {
        "edit_report": effective.to_dict(),
        "edit_ok": effective.ok,
        "edit_round": int(state.get("edit_round") or 0) + 1,
    }

    if effective.ok:
        # 只有通过守卫才落模型，避免脏文档覆盖上一版
        patch.update(
            {
                "doc_model": doc.model_dump(),
                "numbering": doc.numbering,
                "edit_revision": _revision_of(doc),
            }
        )
    else:
        patch["edit_revision"] = current_revision

    return patch
