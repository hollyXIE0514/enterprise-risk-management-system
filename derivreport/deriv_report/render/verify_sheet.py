"""render/verify_sheet.py：一页《核查单》PDF（归档用，不进入报告正文）。

内容全部来自核查快照 / 交接包：任务、版本、签批、哈希、校验计数、放行记录。
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Optional

from ..render.typst import resolve_typst_bin, typst_command


def _esc(text: str) -> str:
    return str(text).replace("\\", "\\\\").replace("#", "\\#").replace("[", "\\[").replace("]", "\\]")


def build_sheet_source(package: dict) -> str:
    verification = package.get("verification") or {}
    hashes = package.get("hashes") or {}
    signature = package.get("signature") or {}
    anchors = verification.get("anchors") or {}
    override = package.get("release_override") or {}
    counts = verification.get("counts") or {}

    rows = [
        ("任务编号", str(package.get("task_id", ""))),
        ("报告版本", f"v{package.get('report_version', '')}"),
        ("审核人", str(signature.get("reviewer") or "—")),
        ("签批时间", str(signature.get("signed_at") or "—")),
        ("内容哈希", str(hashes.get("content_sha256") or "—")),
        ("PDF 哈希", str(hashes.get("pdf_sha256") or "—")),
        ("包哈希", str(package.get("package_sha256") or "—")),
        ("校验结论", "通过" if verification.get("ok") else "存在阻断项"),
        ("阻断 / 提示", f"{verification.get('blocking', 0)} / {verification.get('warnings', 0)}"),
        (
            "锚点可解析率",
            f"{anchors.get('valid', 0)} / {anchors.get('total', 0)}"
            f"（{(anchors.get('rate', 0) or 0) * 100:.2f}%）",
        ),
        ("章节 / 段落", f"{counts.get('chapters', 0)} / {counts.get('paragraphs', 0)}"),
        ("移除主张", str(len(verification.get("removed_claims") or []))),
    ]
    if override:
        rows.append(("知情放行", f"{override.get('reviewer', '')}：{override.get('reason', '')}"))

    table_body = "\n".join(
        f'  [{_esc(k)}], [{_esc(v)}],' for k, v in rows
    )

    return f"""#set page(paper: "a4", margin: (x: 2.2cm, y: 2.0cm))
#set text(font: ("Microsoft YaHei", "Noto Sans CJK SC"), size: 10pt, lang: "zh")
#set par(leading: 0.72em)

#align(center)[
  #text(size: 20pt, weight: 700)[核 查 单]
]
#v(4pt)
#align(center)[
  #text(size: 9pt, fill: rgb("#6b7280"))[本页为核查记录，随报告归档；不进入报告正文]
]
#v(14pt)
#table(
  columns: (26%, 74%),
  stroke: none,
  inset: (x: 6pt, y: 5pt),
  table.hline(stroke: 1pt + rgb("#17212b")),
{table_body}
  table.hline(stroke: 1pt + rgb("#17212b")),
)
#v(16pt)
#text(size: 8.5pt, fill: rgb("#6b7280"))[
  核查范围：结构完整性、数值引用可解析性、主张锚点、辩论裁决、版本与哈希一致性。
  完整的发现项、辩论记录与溯源见核查空间（/verify/{package.get("task_id", "")}）与交接包 JSON。
]
"""


def render_verify_sheet(*, package: dict, out_pdf: Path, workdir: Path) -> Optional[Path]:
    """编译一页核查单；失败返回 None（不阻断发布）。

    注意：Typst 不能直接写入 data/reports（权限/隔离限制），
    先编译到 build 目录，再由 Python 复制到目标位置。
    """
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    sheet_typ = workdir / "verify_sheet.typ"
    sheet_typ.write_text(build_sheet_source(package), encoding="utf-8")
    local_pdf = workdir / "verify_sheet.pdf"

    try:
        proc = subprocess.run(
            [
                *typst_command(resolve_typst_bin()),
                "compile",
                "--root",
                str(workdir),
                str(sheet_typ),
                str(local_pdf),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
    except Exception:
        return None
    if proc.returncode != 0 or not local_pdf.exists():
        return None

    try:
        out_pdf = Path(out_pdf)
        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        if out_pdf.resolve() != local_pdf.resolve():
            shutil.copy2(local_pdf, out_pdf)
    except OSError:
        return local_pdf
    return out_pdf
