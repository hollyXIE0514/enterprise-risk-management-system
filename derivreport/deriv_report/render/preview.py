"""render/preview.py：同步渲染"当前已保存文档"为预览 PDF（v9.1-A）。

从 worker 的 preview 逻辑抽出，供 API 在请求内同步调用：
- 只读任务文档里的 doc_model（已保存版本），不接受未保存 blocks；
- 输出到 `data/reports/<task>/preview/`，不覆盖 `draft/`；
- 返回 revision（doc_model 哈希），供"预览版本 == 已保存版本"校验。
"""

from __future__ import annotations

import json
from pathlib import Path

from ..contracts.doc_model import DocModel
from ..graph.nodes.n7b_apply_edit import revision_of_payload
from .typst import render_report


def render_preview(task: dict) -> dict:
    """task：至少包含 task_id/doc_model/claims/case_bundle_path/derivative_bundle_path。"""
    task_id = task.get("task_id") or ""
    if not task.get("doc_model"):
        return {"ok": False, "error": "尚无文档模型", "revision": "", "pdf": ""}

    case_path = Path(task.get("case_bundle_path") or "")
    deriv_path = Path(task.get("derivative_bundle_path") or "")
    if not case_path.exists() or not deriv_path.exists():
        return {
            "ok": False,
            "error": f"bundle 不存在：{case_path} / {deriv_path}",
            "revision": "",
            "pdf": "",
        }

    from ..adapters.upstream_v3 import build_logical_view

    view = build_logical_view(
        json.loads(case_path.read_text(encoding="utf-8")),
        json.loads(deriv_path.read_text(encoding="utf-8")),
    )
    doc = DocModel.model_validate(task["doc_model"])
    out_dir = Path("data/reports") / task_id / "preview"
    result = render_report(
        view,
        task.get("claims") or [],
        task_id=task_id,
        out_dir=out_dir,
        draft=True,
        doc=doc,
    )
    revision = revision_of_payload(doc.model_dump(mode="json"))
    if not result.ok or not result.pdf:
        return {
            "ok": False,
            "error": "\n".join(result.log[-5:]),
            "revision": revision,
            "pdf": "",
        }
    return {"ok": True, "error": "", "revision": revision, "pdf": str(result.pdf)}
