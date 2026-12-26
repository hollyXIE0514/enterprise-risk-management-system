"""N8：发布——PDF/A-2b + 签批页 + 内容哈希（P6）。

两遍渲染：
1. 先按正式版（无水印）渲染一次，拿到 report.typ 与 data.json，算**内容哈希**；
2. 再把内容哈希与签批信息写进签批页，渲染 PDF/A-2b，算**文件哈希**（PDF 字节）。

内容哈希覆盖「报告源 + 数据表」，不含签批页本身（否则自引用）。
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from ...config import settings
from ...contracts.doc_model import DocModel
from ...publish.versioning import (
    content_signature,
    next_version,
    structure_signature,
)
from ...render.typst import build_data, render_report
from ...render.verify_sheet import render_verify_sheet
from ...store.audit_package import build_package, save_package
from ...store.reports import find_by_content, list_versions, previous_structure
from ...store.verification import save_for_state
from ..state import ReportState, get_view

_OUTPUT_DIR = Path("data/reports")


def content_hash(typ_source: str, data: dict) -> str:
    digest = hashlib.sha256()
    digest.update(typ_source.encode("utf-8"))
    digest.update(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8"))
    return digest.hexdigest()


def file_hash(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def n8_publish(state: ReportState) -> dict:
    if settings.RENDER_BACKEND != "typst":
        return {
            "output_paths": {},
            "compile_log": [f"RENDER_BACKEND={settings.RENDER_BACKEND}，跳过正式件发布"],
        }

    view = get_view(state)
    task_id = state.get("task_id") or view.meta.task_id
    claims = state.get("claims") or []

    raw_doc = state.get("doc_model")
    doc = DocModel.model_validate(raw_doc) if raw_doc else None

    from ...report_spec import REPORT_EDITION_LITE, normalize_edition

    if doc is not None and normalize_edition(state.get("report_edition")) == REPORT_EDITION_LITE:
        from ...lite_facts import contract_mismatches_doc

        mismatches = contract_mismatches_doc(view, doc)
        if mismatches:
            return {
                "output_paths": {},
                "publish_blocked": True,
                "compile_log": [
                    "发布被阻断：主推方案权利义务与实际合约不一致",
                    *[f"{m.get('rule_id')} {m.get('reason')}" for m in mismatches[:5]],
                ],
            }

    sign = dict(state.get("signature") or {})
    reviewer = sign.get("reviewer") or "未署名"
    signed_at = sign.get("signed_at") or datetime.now(timezone.utc).isoformat()

    versions = state.get("versions") or {}

    # 数据表只构建一次（守卫、哈希、交接包共用）
    data = build_data(
        view,
        report_date=state.get("report_date") or view.market_snapshot.as_of.isoformat(),
        task_id=task_id,
    )

    # ---- 版本与幂等（v8-B） ------------------------------------------------
    doc_dict = doc.model_dump(mode="json") if doc is not None else {}
    content_sig = content_signature(doc_dict, data)
    structure_sig = structure_signature(doc_dict)

    local = state.get("local_simulation", False) and not state.get("workspace_copy")
    existing = None if local else find_by_content(task_id, content_sig)
    if existing:
        # 同内容重复发布：返回原产物，不重写文件、不改变哈希
        return {
            "output_paths": existing.get("output_paths") or {},
            "signature": existing.get("signature") or {},
            "report_hash": existing.get("pdf_sha256") or "",
            "compile_log": [
                f"idempotent publish: v{existing.get('report_version')} "
                f"content={content_sig[:12]}"
            ],
        }

    version = next_version(
        [] if local else list_versions(task_id),
        structure_changed=not local and previous_structure(task_id) not in (None, structure_sig),
        content_changed=True,
    )

    # 末页页脚签署行：不含完整哈希（哈希只进核查空间与交接包）
    sign_line = f"v{version}｜{reviewer}｜{signed_at[:10]}"

    out_dir = _OUTPUT_DIR / task_id / f"v{version}" / "final"

    # B 方案：发布态守卫有 BLOCKING 且未放行 → 拒绝出件（防御性，API 层已先拦一次）
    if doc is not None:
        from ...rules.edit_guard import check_document

        guard_report = check_document(doc, claims, data, publish=True)
        blockers = [f for f in guard_report.findings if f.level == "BLOCKING"]
        if blockers and not state.get("release_override"):
            return {
                "output_paths": {},
                "publish_blocked": True,
                "compile_log": [
                    "发布被阻断：存在 BLOCKING 发现且未放行",
                    *[f"{f.rule} {f.message}" for f in blockers[:5]],
                ],
            }

    # 第一遍：无签署行，用于计算内容哈希
    draft_result = render_report(
        view,
        claims,
        task_id=task_id,
        out_dir=out_dir,
        draft=False,
        doc=doc,
    )
    if not draft_result.ok:
        return {
            "output_paths": {},
            "compile_log": ["正式件预渲染失败"] + draft_result.log[-5:],
        }

    digest = content_hash(draft_result.typ_source, draft_result.data)

    # 第二遍：末页签署行 + PDF/A-2b
    final = render_report(
        view,
        claims,
        task_id=task_id,
        out_dir=out_dir,
        draft=False,
        pdf_standard="a-2b",
        doc=doc,
        sign={"line": sign_line, "source_hash": digest},
    )
    if not final.ok or not final.pdf:
        return {
            "output_paths": {},
            "compile_log": ["正式件编译失败"] + final.log[-5:],
        }

    pdf_digest = file_hash(final.pdf)
    signature = {
        "task_id": task_id,
        "reviewer": reviewer,
        "signed_at": signed_at,
        "report_version": version,
        "versions": versions,
        "content_sha256": digest,
        "pdf_sha256": pdf_digest,
        "pdf_path": str(final.pdf),
        "pdf_standard": "a-2b",
    }
    sig_path = Path(final.pdf).parent / "signature.json"
    sig_path.write_text(json.dumps(signature, ensure_ascii=False, indent=2), encoding="utf-8")

    # 核查空间（正式件阶段）：哈希、签批、守卫、溯源全部落库，不进报告
    logs = final.log + [
        f"published: v{version} content={digest[:12]} pdf={pdf_digest[:12]}"
    ]
    package_paths: dict[str, str] = {}
    if doc is not None:
        try:
            typ_file = final.workdir / "report.typ"
            typ_sha = file_hash(typ_file) if typ_file.exists() else ""
            snapshot = save_for_state(
                state,
                stage="final",
                doc=doc,
                data=data,
                view=view,
                hashes={"content_sha256": digest, "pdf_sha256": pdf_digest, "typ_sha256": typ_sha},
                signature=signature,
                page_map=state.get("page_map") or {},
            )
            logs.append("verification: final snapshot saved")

            # 交接包（给下游基座做套保会计审计）
            sources = {}
            for key, ref in (state.get("input_refs") or {}).items():
                path = Path(str(ref))
                if path.exists() and path.is_file():
                    sources[key] = {"path": str(path), "sha256": file_hash(path)}
            package = build_package(
                task_id=task_id,
                report_version=version,
                doc=doc_dict,
                data=data,
                claims=claims,
                snapshot=snapshot,
                signature=signature,
                release_override=state.get("release_override") or {},
                sources=sources,
            )
            pkg_path = Path(final.pdf).parent / "audit-package.json"
            if local:
                save_package(package, pkg_path, file_only=True)
            else:
                save_package(package, pkg_path)
            package_paths["audit_package"] = str(pkg_path)
            logs.append(f"audit-package: {package['package_sha256'][:12]}")

            # 一页《核查单》PDF（归档用）
            sheet = render_verify_sheet(
                package=package,
                out_pdf=Path(final.pdf).parent / "verify-sheet.pdf",
                workdir=final.workdir,
            )
            if sheet:
                package_paths["verify_sheet"] = str(sheet)
                logs.append("verify-sheet: ok")
            else:
                logs.append("verify-sheet: 编译失败（不阻断发布）")
        except Exception as exc:  # 核查/交接包失败不阻断发布，但要留痕
            logs.append(f"verification/audit-package 失败：{exc}")

    output_paths = {
        "pdf": str(final.pdf),
        "typ": str(final.workdir / "report.typ"),
        "data": str(final.workdir / "data.json"),
        "signature": str(sig_path),
        "report_version": version,
        **package_paths,
    }
    if doc is not None and not local:
        try:
            from ...store.reports import save_published

            save_published(
                task_id=task_id,
                report_version=version,
                content_signature=content_sig,
                structure_signature=structure_sig,
                output_paths=output_paths,
                signature=signature,
                pdf_sha256=pdf_digest,
            )
        except Exception as exc:
            logs.append(f"reports 落库失败：{exc}")

    return {
        "output_paths": output_paths,
        "signature": signature,
        "report_hash": pdf_digest,
        "compile_log": logs,
    }
