"""N7a：Typst 排版 + 编辑视图 + 页码映射（P3）。

一次产出三件东西：
1. 草稿 PDF（印刷件，带水印）；
2. `edit_view.html`（近似排版的编辑视图，数值渲染为不可编辑的 chip）；
3. `page_map.json`（块 → 页码，供"编辑视图 ↔ 印刷预览"互相定位）。

状态里只留**路径与哈希**，不塞全文，避免 checkpoint 膨胀。
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from ...config import settings
from ...contracts.doc_model import DocModel
from ...render.edit_view import write_edit_view
from ...render.page_map import build_page_map, write_page_map
from ...render.typst import render_report
from ...store.verification import save_for_state
from ..state import ReportState, get_view

_OUTPUT_DIR = Path("data/reports")


def _state_doc(state: ReportState) -> DocModel | None:
    raw = state.get("doc_model")
    if not raw:
        return None
    try:
        return DocModel.model_validate(raw)
    except Exception:  # 结构异常时回退到重新构建，不让排版被脏状态卡死
        return None


def n7a_typeset(state: ReportState) -> dict:
    if settings.RENDER_BACKEND != "typst":
        return {
            "draft_pdf": None,
            "compile_log": [f"RENDER_BACKEND={settings.RENDER_BACKEND}，跳过 Typst 排版"],
        }

    view = get_view(state)
    task_id = state.get("task_id") or view.meta.task_id
    out_dir = _OUTPUT_DIR / task_id / "draft"

    result = render_report(
        view,
        state.get("claims") or [],
        task_id=task_id,
        out_dir=out_dir,
        draft=True,
        doc=_state_doc(state),
        report_edition=state.get("report_edition", "detailed"),
    )

    typ_file = result.workdir / "report.typ"
    artifacts: dict[str, str] = {
        "typ": str(typ_file),
        "data": str(result.workdir / "data.json"),
        "pdf_workdir": str(result.workdir),
        "sha256": hashlib.sha256(typ_file.read_bytes()).hexdigest() if typ_file.exists() else "",
    }
    logs = list(result.log)

    # 块 → 页码映射（失败不阻断出件，只降级为"无跳转"）
    page_map: dict[str, int] = {}
    mapped = build_page_map(result.workdir)
    if mapped.ok:
        page_map = mapped.pages
        path = write_page_map(result.workdir, mapped)
        artifacts["page_map"] = str(path)
        try:
            shutil.copy2(path, out_dir / "page_map.json")
        except OSError:
            pass
        logs.append(f"page_map: {len(page_map)} blocks in {mapped.elapsed_ms}ms")
    else:
        logs.extend(["page_map 失败：" + line for line in mapped.log[:3]])

    # 编辑视图（近似排版；数值是 chip）
    edit_path = write_edit_view(
        result.doc, result.data, out_dir / "edit_view.html", draft=True, pages=page_map
    )
    artifacts["edit_view"] = str(edit_path)

    # 核查空间（草稿阶段）：核验结果不进报告，只落 dr_verifications
    try:
        save_for_state(
            state,
            stage="draft",
            doc=result.doc,
            data=result.data,
            view=view,
            hashes={"typ_sha256": artifacts["sha256"]},
            page_map=page_map,
        )
        logs.append("verification: draft snapshot saved")
    except Exception as exc:  # 核查落库失败不影响出件，但要留痕
        logs.append(f"verification 落库失败：{exc}")

    return {
        "doc_model": result.doc.model_dump(),
        "numbering": result.doc.numbering,
        "typ_path": artifacts["typ"],
        "typ_sha256": artifacts["sha256"],
        "draft_pdf": str(result.pdf) if result.pdf else None,
        "draft_artifacts": artifacts,
        "page_map": page_map,
        "compile_log": logs + [f"elapsed={result.elapsed_ms}ms cached={result.cached}"],
    }
