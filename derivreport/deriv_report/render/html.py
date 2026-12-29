"""render/html.py：报告 HTML（网页预览）。

与 PDF **同源**：直接渲染 Document Model。
- 章节/小节编号与 PDF 完全一致（第N章 / N.M / N.M.K）；
- 表格、图注编号一致（图 N-M / 表 N-M）；
- 正文段首行缩进 2 字符。

说明：HTML 是网页预览（分页以 PDF 为准），但**内容与编号不再另算一套**。
"""

from __future__ import annotations

import html as _html
from typing import Callable

from ..contracts.doc_model import DocModel, Segment
from ..contracts.logical import LogicalView
from ..report_spec import (
    REPORT_EDITION_LITE,
    SECTION_TITLE,
    SUB_TITLE,
    chapter_label,
    chapter_seq_for,
    edition_index,
    normalize_edition,
    section_label,
    section_label_for,
    sub_label,
    sub_label_for,
)
from .charts import (
    case_shock_comparison,
    clause_match_matrix,
    company_profile_chart,
    demand_layer_chart,
    exposure_sensitivity,
    payoff_diagram,
    price_history,
    risk_path_diagram,
    scenario_comparison,
)
from .inline import segment_marks

_CHARTS: dict[str, Callable[[LogicalView], str]] = {
    "fig_s02": company_profile_chart,
    "fig_s03": risk_path_diagram,
    "fig_s04": demand_layer_chart,
    "fig_s05": case_shock_comparison,
    "fig_s06": clause_match_matrix,
    "fig_s07": payoff_diagram,
    "fig_s08": price_history,
    "fig_s09": scenario_comparison,
    "fig_s11": exposure_sensitivity,
}

_CSS = """
:root { --ink:#1a365d; --accent:#2b6cb0; --highlight:#ed8936; --line:#cbd5e0; --bg-soft:#f7fafc; }
* { box-sizing:border-box; }
body { font-family:"Microsoft YaHei","SimHei","SimSun",sans-serif; color:var(--ink); line-height:1.85; max-width:860px; margin:0 auto; padding:2rem 2rem 4rem; font-size:15px; }
.cover { text-align:center; padding:5rem 1rem; border-bottom:3px solid var(--ink); }
.cover .kicker { color:var(--accent); letter-spacing:.2em; font-size:.9rem; margin-bottom:1rem; }
.cover h1 { font-size:2.2rem; margin:.5rem 0; }
.cover .subtitle { font-size:1.1rem; color:#4a5568; margin:.5rem 0 2rem; }
.cover .meta { display:inline-block; text-align:left; font-size:.95rem; color:#4a5568; }
.cover .meta div { margin:.25rem 0; }
.cover .confidential { margin-top:2rem; color:var(--highlight); font-weight:600; letter-spacing:.15em; }
.toc h2 { border-bottom:2px solid var(--ink); padding-bottom:.4rem; }
.toc ol { list-style:none; padding:0; }
.toc li { padding:.3rem 0; }
.toc li.lv1 { border-bottom:1px dotted var(--line); margin-top:.4rem; }
.toc li.lv2 { padding-left:2em; font-size:.95rem; color:#4a5568; }
h1.chapter { font-size:1.5rem; color:var(--ink); border-bottom:2px solid var(--ink); padding-bottom:.5rem; margin-top:2.5rem; }
h2.sec { font-size:1.15rem; color:var(--accent); margin-top:1.8rem; }
h3.subsec { font-size:1rem; color:#2d3748; margin-top:1.2rem; }
p.para, p.lead { text-align:justify; text-indent:2em; margin:.7rem 0; }
table.three-line { width:100%; border-collapse:collapse; margin:1rem 0; }
table.three-line caption { caption-side:top; text-align:center; font-weight:600; padding-bottom:.5rem; }
table.three-line th, table.three-line td { padding:.55rem .7rem; text-align:left; }
table.three-line thead th { border-top:2px solid var(--ink); border-bottom:1px solid var(--ink); background:var(--bg-soft); font-weight:600; }
table.three-line tbody tr:last-child td { border-bottom:2px solid var(--ink); }
table.three-line td.num { text-align:right; font-family:Arial,sans-serif; }
.figure { text-align:center; margin:1.5rem 0; }
.figure figcaption { margin-top:.5rem; font-size:.85rem; color:#4a5568; }
@media print { body { font-size:12px; } h1.chapter { page-break-before:always; } }
"""


def _disp(value) -> str:
    if isinstance(value, dict):
        return str(value.get("display", ""))
    return str(value)


def _lookup(data: dict, segment: Segment) -> str:
    """按命名空间取显示值（与 Typst 的 #mr/#case 等一致）。"""
    ns, ref, field = segment.ns or "mr", segment.ref or "", segment.field or ""
    try:
        if ns == "mr":
            if ref.upper().startswith("SNP-"):
                return _disp(data["snap"][ref][field])
            return _disp(data["model"][ref][field])
        if ns == "case":
            return _disp(data["case"][ref][field])
        if ns == "fact":
            return _disp(data["facts"][ref])
        if ns == "snap":
            return _disp(data["snap"][ref][field])
        if ns == "static":
            return _disp(data["static"][ref])
        if ns == "ctx":
            return _disp(data["ctx"][ref][field])
    except (KeyError, TypeError):
        return "—"
    return "—"


def _escape(text: str) -> str:
    return _html.escape(text or "", quote=False)


def _segments_html(segments: list[Segment], data: dict, labels: dict[str, str]) -> str:
    parts: list[str] = []
    for seg in segments:
        if seg.t == "text":
            body = _escape(seg.v or "")
            bold, italic = segment_marks(seg)
            if italic:
                body = f"<em>{body}</em>"
            if bold:
                body = f"<strong>{body}</strong>"
            parts.append(body)
        elif seg.t == "value":
            parts.append(f"<span class='val'>{_escape(_lookup(data, seg))}</span>")
        elif seg.t == "ref":
            label = labels.get(seg.target or "", seg.target or "")
            parts.append(f"<span class='ref'>{_escape(label)}</span>")
    return "".join(parts)


def _table_html(block, data: dict, label: str) -> str:
    head = "".join(f"<th>{_escape(col.label)}</th>" for col in block.columns)
    rows: list[str] = []
    for row in block.rows:
        cells = []
        for col in block.columns:
            text = _segments_html(row.cells.get(col.key, []), data, {})
            align = " class='num'" if col.align == "right" else ""
            cells.append(f"<td{align}>{text}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    caption = f"<caption>{_escape(label)} {_escape(block.caption or '')}</caption>"
    return (
        f"<table class='three-line'>{caption}<thead><tr>{head}</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _figure_html(view: LogicalView, block, label: str, edition: str = "detailed") -> str:
    chart = _CHARTS.get(block.chart_id or "")
    if normalize_edition(edition) == REPORT_EDITION_LITE:
        from .lite import LITE_FIGURES
        entry = LITE_FIGURES.get(block.chapter_id or "")
        svg = entry[0](view) if entry else ""
    else:
        from ..claims.research import enabled
        if enabled(view):
            from .research import figure
            svg = figure(view, block.chapter_id)
        elif chart:
            svg = chart(view)
        else:
            return ''
    if not svg:
        return ''
    caption = f"{label}　{block.figure_caption or ''}"
    return (
        f"<figure class='figure'><img src='{svg}' style='max-width:100%;' alt='{_escape(block.figure_caption or '')}'>"
        f"<figcaption>{_escape(caption)}</figcaption></figure>"
    )


def _number_labels(doc: DocModel) -> dict[str, str]:
    """块 → 图/表编号（与 PDF 同规则：图 N-M / 表 N-M）。"""
    chapter_seq = chapter_seq_for(getattr(doc, "report_edition", "detailed"))

    labels: dict[str, str] = {}
    counters: dict[tuple[str, str], int] = {}
    for block in doc.blocks:
        if block.type in ("figure", "table"):
            chapter = block.chapter_id or "S01"
            seq = chapter_seq.get(chapter, 1)
            counters[(chapter, block.type)] = counters.get((chapter, block.type), 0) + 1
            prefix = "图" if block.type == "figure" else "表"
            labels[block.block_id] = f"{prefix} {seq}-{counters[(chapter, block.type)]}"
    return labels


_LITE_CSS = (
    ".cover-card{display:inline-block;text-align:left;margin-top:1.5rem;"
    "border-left:3px solid var(--accent);background:#f7f9fc;padding:.8rem 1.2rem;font-size:.9rem;}"
    ".cover-card h4{margin:0 0 .4rem;font-size:.95rem;}"
    ".cover-card td{padding:.2rem .8rem .2rem 0;vertical-align:top;}"
    ".cover-card td.k{color:#5a6b82;white-space:nowrap;}"
)


def _toc(doc: DocModel) -> str:
    """按文档顺序输出：章节 → 其下小节（不跨章堆叠）。"""
    edition = normalize_edition(getattr(doc, "report_edition", "detailed"))
    index = edition_index(edition)
    is_lite = edition == REPORT_EDITION_LITE
    items: list[str] = []
    seen: set[str] = set()
    for block in doc.blocks:
        if block.type == "chapter":
            title = block.segments[0].v if block.segments else ""
            items.append(
                f"<li class='lv1'>{_escape(chapter_label(block.chapter_id))} {_escape(title)}</li>"
            )
        elif block.type == "paragraph" and block.section_id and block.section_id not in seen:
            seen.add(block.section_id)
            label = section_label_for(block.section_id, edition) if is_lite else section_label(block.section_id)
            title = index["section_titles"].get(block.section_id, "")
            items.append(
                f"<li class='lv2'>{_escape(label)} {_escape(title)}</li>"
            )
    return "<nav class='toc'><h2>目录</h2><ol>" + "".join(items) + "</ol></nav>"


def render_report_html(view: LogicalView, doc: DocModel, data: dict, task_id: str) -> str:
    """Document Model → HTML（与 PDF 同源同编号）。"""
    company = view.company_profile.company_name
    report_date = doc.report_date
    labels = _number_labels(doc)
    edition = normalize_edition(getattr(doc, "report_edition", "detailed"))
    index = edition_index(edition)
    is_lite = edition == REPORT_EDITION_LITE
    if is_lite:
        from .lite_html import render_lite_report_html

        return render_lite_report_html(view, doc, data, task_id)

    body: list[str] = []
    current_section: str | None = None
    current_sub: str | None = None

    for block in doc.blocks:
        if block.type == "chapter":
            current_section = None
            current_sub = None
            title = block.segments[0].v if block.segments else index["titles"].get(block.chapter_id, "")
            body.append(
                f"<h1 class='chapter'>{_escape(chapter_label(block.chapter_id))} {_escape(title)}</h1>"
            )
            continue

        if block.type == "paragraph":
            if block.section_id and block.section_id != current_section:
                current_section = block.section_id
                current_sub = None
                label = section_label_for(block.section_id, edition) if is_lite else section_label(block.section_id)
                body.append(
                    f"<h2 class='sec'>{_escape(label)} "
                    f"{_escape(index['section_titles'].get(block.section_id, ''))}</h2>"
                )
            if block.sub_id and block.sub_id != current_sub:
                current_sub = block.sub_id
                label = sub_label_for(block.sub_id, edition) if is_lite else sub_label(block.sub_id)
                body.append(
                    f"<h3 class='subsec'>{_escape(label)} "
                    f"{_escape(index['sub_titles'].get(block.sub_id, ''))}</h3>"
                )
            if block.role == "quote":
                body.append(f"<blockquote class='note'>{_segments_html(block.segments, data, labels)}</blockquote>")
            else:
                cls = "lead" if block.role == "lead" else "para"
                body.append(f"<p class='{cls}'>{_segments_html(block.segments, data, labels)}</p>")
            continue

        if block.type == "table":
            body.append(_table_html(block, data, labels.get(block.block_id, "")))
            continue

        if block.type == "figure":
            body.append(_figure_html(view, block, labels.get(block.block_id, ""), edition))
            continue

    cover_items_html = ""
    if getattr(doc, "cover_items", None):
        rows = "".join(
            f"<tr><td class='k'>{_escape(item.label)}</td><td>{_segments_html(item.segments, data, labels)}</td></tr>"
            for item in doc.cover_items
        )
        cover_items_html = f"<div class='cover-card'><h4>方案要素卡</h4><table>{rows}</table></div>"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_escape(company)} · 衍生品风险管理方案报告</title>
<style>{_CSS}{_LITE_CSS if cover_items_html else ''}</style>
</head>
<body>
<section class="cover">
  <div class="kicker">DERIVATIVE RISK MANAGEMENT REPORT</div>
  <h1>衍生品风险管理方案报告</h1>
  <div class="subtitle">{_escape(doc.subtitle or f"{doc.underlying}价格风险的对冲策略评估")}</div>
  <div class="meta">
    <div>企业：{_escape(company)}</div>
    <div>任务：{_escape(task_id)}</div>
    <div>日期：{_escape(report_date)}</div>
  </div>
  {cover_items_html}
  <div class="confidential">机 密 · 仅供内部风险管理决策使用</div>
</section>
{_toc(doc)}
{''.join(body)}
</body>
</html>
"""
