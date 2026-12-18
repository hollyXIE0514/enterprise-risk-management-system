"""render/typst_emit.py：Document Model → report.typ 源码（P2）。

纪律：
- 正文文字一律转义；数值一律变成 `#mr(...)` 一类的**函数调用**，源码中不出现字面数字；
- 图表编号来自 `numbering`（ADR-10），Typst 侧不自行编号；
- 交叉引用片段渲染成已算好的标签文本（"图 2-1"）。
"""

from __future__ import annotations

from ..contracts.doc_model import Block, Column, DocModel, Segment
from ..contracts.result import CHAPTER_TITLES
from ..report_spec import SECTION_TITLE, SUB_TITLE, chapter_label, section_label, sub_label
from .inline import escape_string, escape_typst, segment_marks
from .numbering import Numbering


def _value_call(seg: Segment) -> str:
    ns = seg.ns or "mr"
    ref = escape_string(seg.ref or "")
    if ns in ("fact", "static"):
        fn = {"fact": "fact", "static": "staticval"}[ns]
        return f'#{fn}("{ref}")'
    if ns == "ctx":
        return f'#ctxfield("{ref}", "{escape_string(seg.field or "title")}")'
    if ns == "case":
        return f'#casefield("{ref}", "{escape_string(seg.field or "event_name")}")'
    if ns == "snap" or (ns == "mr" and (seg.ref or "").upper().startswith("SNP-")):
        # 容错：模型偶发把快照写成 {{mr:SNP-001.x}}，渲染层按快照解析
        return f'#snapval("{ref}", "{escape_string(seg.field or "")}")'
    # mr
    fn = "mrnum" if seg.fmt == "num" else "mr"
    return f'#{fn}("{ref}", "{escape_string(seg.field or "")}")'


def emit_segment(seg: Segment, numbering: Numbering | None) -> str:
    """单个片段 → Typst 源码片段（文本片段应用加粗/斜体）。"""
    if seg.t == "text":
        body = escape_typst(seg.v or "")
        bold, italic = segment_marks(seg)
        if italic:
            body = f"#emph[{body}]"
        if bold:
            body = f"#strong[{body}]"
        return body
    if seg.t == "value":
        return _value_call(seg)
    if seg.t == "ref":
        if seg.kind and seg.target:
            label = (numbering.label(seg.kind, seg.target) if numbering else None) or (
                f"[未解析:{seg.kind}:{seg.target}]"
            )
            return escape_typst(label)
        return ""
    return ""


def emit_segments(segments: list[Segment], numbering: Numbering | None) -> str:
    return "".join(emit_segment(seg, numbering) for seg in segments)


def _table_typ(block: Block, numbering: Numbering | None) -> str:
    headers = ", ".join(f"[{escape_typst(col.label)}]" for col in block.columns)
    widths = "(" + ", ".join(col.width or "1fr" for col in block.columns) + ")"
    aligns = "(" + ", ".join(col.align for col in block.columns) + ")"

    row_lines: list[str] = []
    for row in block.rows:
        cells = []
        for col in block.columns:
            segs = row.cells.get(col.key) or []
            cells.append("[" + (emit_segments(segs, numbering) or "—") + "]")
        row_lines.append("    (" + ", ".join(cells) + ")")

    caption = f"{block.number} {block.caption}" if block.number else (block.caption or "")
    body = ",\n".join(row_lines)
    return (
        f'#report-table("{escape_string(caption)}",\n'
        f"  ({headers}),\n"
        f"  (\n{body},\n  ),\n"
        f"  widths: {widths},\n"
        f"  aligns: {aligns},\n"
        f")"
    )


def _figure_typ(block: Block) -> str:
    number = block.number or ""
    caption = block.figure_caption or ""
    return (
        f'#report-figure("{escape_string(block.src or "")}", '
        f'"{escape_string(number)}", "{escape_typst(caption)}")'
    )


def _marker(block: Block) -> str:
    """块锚点：零宽 metadata + 唯一标签，供 `typst eval` 反查所在页码。"""
    return (
        f'#metadata(("{block.block_id}", "{block.type}")) '
        f"<blk-{block.block_id}>"
    )


def emit_typst(
    doc: DocModel,
    *,
    draft: bool = True,
    report_title: str = "衍生品风险管理方案报告",
    numbering: Numbering | None = None,
    subtitle: str | None = None,
    sign: dict | None = None,
) -> str:
    """整份文档 → report.typ 源码。"""
    if numbering is None:
        numbering = Numbering(labels=dict(doc.numbering))

    company = doc.company
    simulated = doc.report_type in ("SYNTHETIC_FUTURES", "SYNTHETIC_MULTIBATCH")
    research = simulated and any(b.section_id for b in doc.blocks)
    simulation_flag = "simulation: true, " if simulated else ""
    subtitle = subtitle or doc.subtitle or f"{doc.underlying}价格风险的对冲策略评估"

    lines: list[str] = [
        '#import "template.typ": *',
        "",
        f'#show: report.with({simulation_flag}company: "{escape_string(company)}", '
        f'report-title: "{escape_string(report_title)}", draft: {str(draft).lower()}, '
        f'sign-line: "{escape_string(str((sign or {}).get("line", "")))}")',
        "#cover(" + simulation_flag,
        f'  company: "{escape_string(company)}",',
        f'  report-title: "{escape_string(report_title)}",',
        f'  subtitle: "{escape_string(subtitle)}",',
        f'  task-id: "{escape_string(doc.task_id)}",',
        f'  date-text: "{escape_string(doc.report_date)}",',
        f"  draft: {str(draft).lower()},",
        ")",
        "#pagebreak()",
        "#toc()",
    ]

    current_chapter: str | None = None
    current_section: str | None = None
    current_sub: str | None = None

    for block in doc.blocks:
        if block.type == "chapter":
            first_chapter = current_chapter is None
            current_chapter = block.chapter_id
            current_section = None
            current_sub = None
            title = block.segments[0].v if block.segments else CHAPTER_TITLES.get(block.chapter_id, "")
            if research or not simulated or block.chapter_id in ("S01", "S04", "S08", "S09"):
                lines.append("#pagebreak()")
            else:
                lines.append("#v(24pt)")
            if first_chapter:
                # 前置（封面/目录）不编号：正文从第 1 章重新计为第 1 页
                lines.append("#counter(page).update(1)")
                lines.append("#body-started.update(true)")
            lines.append(_marker(block))
            lines.append(
                f'#heading(level: 1, outlined: true)[{chapter_label(block.chapter_id)}　{escape_typst(title or "")}]'
            )
            continue

        if block.type == "paragraph":
            if block.section_id and block.section_id != current_section:
                current_section = block.section_id
                current_sub = None
                label = section_label(block.section_id)
                title = SECTION_TITLE.get(block.section_id, "")
                lines.append(
                    f'#heading(level: 2, outlined: true)[{label}　{escape_typst(title)}]'
                )
            if block.sub_id and block.sub_id != current_sub:
                current_sub = block.sub_id
                label = sub_label(block.sub_id)
                title = SUB_TITLE.get(block.sub_id, "")
                lines.append(
                    f'#heading(level: 3, outlined: false)[{label}　{escape_typst(title)}]'
                )
            body = emit_segments(block.segments, numbering)
            marker = _marker(block)
            if block.role == "lead":
                lines.append(f"{marker}\n#lead[{body}]")
            elif block.role == "quote":
                lines.append(f"{marker}\n#note[{body}]")
            else:
                lines.append(f"{marker}\n#para[{body}]")
            continue

        if block.type == "table":
            lines.append(_marker(block))
            lines.append(_table_typ(block, numbering))
            continue

        if block.type == "figure":
            lines.append(_marker(block))
            lines.append(_figure_typ(block))
            continue

    return "\n".join(lines) + "\n"
