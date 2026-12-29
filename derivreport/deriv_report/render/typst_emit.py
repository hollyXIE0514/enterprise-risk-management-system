"""render/typst_emit.py：Document Model → report.typ 源码（P2）。

纪律：
- 正文文字一律转义；数值一律变成 `#mr(...)` 一类的**函数调用**，源码中不出现字面数字；
- 图表编号来自 `numbering`（ADR-10），Typst 侧不自行编号；
- 交叉引用片段渲染成已算好的标签文本（"图 2-1"）。
"""

from __future__ import annotations

from ..contracts.doc_model import Block, Column, DocModel, Segment
from ..contracts.result import CHAPTER_TITLES
from ..report_spec import (
    REPORT_EDITION_LITE,
    chapter_label,
    edition_index,
    normalize_edition,
    section_label,
    section_label_for,
    sub_label,
    sub_label_for,
)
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


def _table_typ_lite(block: Block, numbering: Numbering | None) -> str:
    """精炼版表格 → `#data-table(...)`（保留数值引用与列宽/对齐）。"""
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

    body = ",\n".join(row_lines)
    kpi = "true" if getattr(block, "table_id", "") == "lite_tab_s01_kpi" else "false"
    dense = "true" if len(block.columns) >= 6 else "false"
    return (
        f'#data-table("{escape_string(block.number or "")}", '
        f'"{escape_string(block.caption or "")}",\n'
        f"  ({headers},),\n"
        f"  (\n{body},\n  ),\n"
        f"  widths: {widths},\n"
        f"  aligns: {aligns},\n"
        f"  kpi: {kpi},\n"
        f"  dense: {dense},\n"
        f")"
    )


def _figure_typ_lite(block: Block) -> str:
    return (
        f'#data-figure("{escape_string(block.number or "")}", '
        f'"{escape_typst(block.figure_caption or "")}", '
        f'"{escape_string(block.src or "")}")'
    )


def _cover_item_map(doc: DocModel, numbering: Numbering | None) -> dict[str, str]:
    return {
        item.label: emit_segments(item.segments, numbering)
        for item in (getattr(doc, "cover_items", None) or [])
    }


def _pick(items: dict[str, str], *names: str) -> tuple[str, str]:
    for name in names:
        if name in items:
            return name, items[name]
    return "", ""


def _emit_typst_lite(
    doc: DocModel,
    *,
    draft: bool,
    report_title: str,
    numbering: Numbering,
    subtitle: str | None,
    sign: dict | None,
) -> str:
    """精炼版 report.typ：新视觉版式（封面 / 目录 / 章节 / 表卡 / 图卡）。"""
    edition = REPORT_EDITION_LITE
    index = edition_index(edition)
    simulated = doc.report_type in ("SYNTHETIC_FUTURES", "SYNTHETIC_MULTIBATCH")
    cover = _cover_item_map(doc, numbering)

    # 标题两行：公司简称 + 主题（与封面预览一致）
    sub = subtitle or doc.subtitle or f"{doc.company} · {doc.underlying}价格风险管理方案（精炼版）"
    if " · " in sub:
        short_name, theme = sub.split(" · ", 1)
    else:
        short_name, theme = doc.company, sub
    theme = theme.replace("（精炼版）", "").strip() or f"{doc.underlying}价格风险管理方案"
    title_lines = (short_name.strip() or doc.company, theme)

    hero_label, hero_value = _pick(cover, "主推结构", "主推方案")
    if not hero_label and cover:
        hero_label = next(iter(cover))
        hero_value = cover[hero_label]
    band_label = next((k for k in cover if "有效" in k and k.endswith("带")), "有效成本带")
    band_value = cover.get(band_label, "")

    stat_labels = [k for k in ("月采购敞口", "标的与期初价") if k in cover]
    used = {hero_label, band_label, *stat_labels, "方案日期", "出品方", "数据口径"}
    for k in cover:
        if k not in used:
            stat_labels.append(k)
            used.add(k)
    stats = ",\n  ".join(
        f'("{escape_string(k)}", [{cover[k]}])' for k in stat_labels
    )
    meta_pairs = [
        ("方案日期", cover.get("方案日期", escape_typst(doc.report_date))),
        ("出品方", cover.get("出品方", "DerivReport · 风险管理报告模块")),
        ("数据口径", cover.get("数据口径", "合成数据演练" if simulated else "模型测算与情景推演")),
        ("任务编号", escape_typst(doc.task_id)),
    ]
    meta = ",\n  ".join(
        f'("{escape_string(k)}", [{v}])' for k, v in meta_pairs
    )

    sim_flag = "true" if simulated else "false"
    sign_line = str((sign or {}).get("line", ""))
    lines: list[str] = [
        "// 精炼版报告（lite_theme.typ）",
        '#import "lite_theme.typ": *',
        "",
        "#show: lite-report.with(",
        f'  company: "{escape_string(doc.company)}",',
        f'  report-title: "{escape_string(report_title)}",',
        f"  draft: {str(draft).lower()},",
        f"  simulation: {sim_flag},",
        f'  sign-line: "{escape_string(sign_line)}",',
        ")",
        "",
        "#cover-page(",
        "  title-lines: (" + ", ".join(f'"{escape_string(x)}"' for x in title_lines) + ",),",
        f'  tag: "{escape_string(report_title)} · 精炼版",',
        f'  subtitle: "{escape_string(doc.company)} · 估值日 {escape_string(doc.report_date)}",',
        '  hero-label: "' + escape_string(hero_label or "主推结构") + '",',
        f"  hero-value: [{hero_value}],",
        '  band-label: "' + escape_string(band_label) + '",',
        f"  band-value: [{band_value}],",
        f"  stats: (\n  {stats},\n  )," if stats else "  stats: (),",
        f"  meta: (\n  {meta},\n  ),",
        f'  company: "{escape_string(doc.company)}",',
        f'  task-id: "{escape_string(doc.task_id)}",',
        f'  date-text: "{escape_string(doc.report_date)}",',
        f"  simulation: {sim_flag},",
        ")",
        "",
        "#pagebreak()",
        "#toc-head()",
    ]

    # 目录：只列出正文中实际存在的章节/小节，页码由标签反查（正文第 1 页起）
    chapter_titles: dict[str, str] = {}
    present_sections: set[str] = set()
    present_chapters: list[str] = []
    for block in doc.blocks:
        if block.type == "chapter":
            ch_id = block.chapter_id or ""
            if ch_id not in chapter_titles:
                present_chapters.append(ch_id)
                chapter_titles[ch_id] = block.segments[0].v if block.segments else (
                    index["titles"].get(ch_id) or CHAPTER_TITLES.get(ch_id, "")
                )
        elif block.section_id:
            present_sections.add(block.section_id)

    for ch in index["spec"]:
        cid = ch.chapter_id
        if cid not in chapter_titles:
            continue
        num = index["seq"].get(cid)
        seq = f"{int(num):02d}" if isinstance(num, int) else cid.replace("S", "")
        title = chapter_titles[cid] or ch.title
        lines.append(
            f'#toc-chapter("{escape_string(seq)}", "{escape_string(title)}", <ch-{cid}>)'
        )
        for sec in ch.sections:
            tail = sec.key.split(".")[-1]
            sec_id = f"{cid}.{tail}"
            if sec_id not in present_sections:
                continue
            sec_title = index["section_titles"].get(sec_id, sec.title)
            lines.append(
                f'#toc-section("{escape_string(sec.key)}", "{escape_string(sec_title)}", '
                f"<sec-{cid}-{tail}>)"
            )

    current_chapter: str | None = None
    current_section: str | None = None
    current_sub: str | None = None
    for block in doc.blocks:
        if block.type == "chapter":
            current_chapter = block.chapter_id
            current_section = None
            current_sub = None
            title = chapter_titles.get(block.chapter_id or "", "")
            seq_num = index["seq"].get(block.chapter_id or "", 0)
            ch_no = str(seq_num) if seq_num else ((block.chapter_id or "").replace("S", "").lstrip("0") or "1")
            lines.append("#pagebreak()")
            lines.append(_marker(block))
            lines.append(
                f'#chapter-head("{escape_string(ch_no)}", "{escape_string(title)}") '
                f"<ch-{block.chapter_id}>"
            )
            continue

        if block.type == "paragraph":
            if block.section_id and block.section_id != current_section:
                current_section = block.section_id
                current_sub = None
                label = section_label_for(block.section_id, edition)
                title = index["section_titles"].get(block.section_id, "")
                label_name = "sec-" + block.section_id.replace(".", "-")
                lines.append(
                    f'#section-head("{escape_string(label)}", "{escape_string(title)}") '
                    f"<{label_name}>"
                )
            if block.sub_id and block.sub_id != current_sub:
                current_sub = block.sub_id
                label = sub_label_for(block.sub_id, edition)
                title = index["sub_titles"].get(block.sub_id, "")
                lines.append(f'#sub-head("{escape_string(label)}", "{escape_string(title)}")')
            body = emit_segments(block.segments, numbering)
            marker = _marker(block)
            if block.role == "lead":
                lines.append(f"{marker}\n#guide[{body}]")
            elif block.role == "quote":
                lines.append(f"{marker}\n#legal-note[{body}]")
            else:
                lines.append(f"{marker}\n#body-para[{body}]")
            continue

        if block.type == "table":
            lines.append(_marker(block))
            lines.append(_table_typ_lite(block, numbering))
            continue

        if block.type == "figure":
            lines.append(_marker(block))
            lines.append(_figure_typ_lite(block))
            continue

    return "\n".join(lines) + "\n"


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

    edition = normalize_edition(getattr(doc, "report_edition", "detailed"))
    index = edition_index(edition)
    is_lite = edition == REPORT_EDITION_LITE
    if is_lite:
        return _emit_typst_lite(
            doc,
            draft=draft,
            report_title=report_title,
            numbering=numbering,
            subtitle=subtitle,
            sign=sign,
        )

    company = doc.company
    simulated = doc.report_type in ("SYNTHETIC_FUTURES", "SYNTHETIC_MULTIBATCH")
    research = simulated and not is_lite and any(b.section_id for b in doc.blocks)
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
    ]
    if getattr(doc, "cover_items", None):
        items = []
        for item in doc.cover_items:
            items.append(f'("{escape_string(item.label)}", [{emit_segments(item.segments, numbering)}])')
        lines.append("#cover-card((" + ",\n  ".join(items) + ",))")
    lines.extend(["#pagebreak()", "#toc()"])

    current_chapter: str | None = None
    current_section: str | None = None
    current_sub: str | None = None

    for block in doc.blocks:
        if block.type == "chapter":
            first_chapter = current_chapter is None
            current_chapter = block.chapter_id
            current_section = None
            current_sub = None
            title = block.segments[0].v if block.segments else (
                index["titles"].get(block.chapter_id) or CHAPTER_TITLES.get(block.chapter_id, "")
            )
            if is_lite or research or not simulated or block.chapter_id in ("S01", "S04", "S08", "S09"):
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
                if is_lite:
                    label = section_label_for(block.section_id, edition)
                    title = index["section_titles"].get(block.section_id, "")
                else:
                    label = section_label(block.section_id)
                    title = index["section_titles"].get(block.section_id, "")
                lines.append(
                    f'#heading(level: 2, outlined: true)[{label}　{escape_typst(title)}]'
                )
            if block.sub_id and block.sub_id != current_sub:
                current_sub = block.sub_id
                if is_lite:
                    label = sub_label_for(block.sub_id, edition)
                    title = index["sub_titles"].get(block.sub_id, "")
                else:
                    label = sub_label(block.sub_id)
                    title = index["sub_titles"].get(block.sub_id, "")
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
