"""render/edit_view.py：Document Model → HTML 编辑视图（P3）。

定位：**近似排版的可编辑视图**，与 Typst 印刷件共享同一套版式 token
（字体、字号、行距、版心宽度），用于"在预览上直接改文字"。

与印刷件的关系：
- 内容同源（同一个 DocModel），因此不会出现"两份内容"；
- 分页不同（HTML 不分页），所以另有"印刷预览"标签页，通过 `page_map` 跳转。

数值一律渲染为 `span.chip[data-ref]`：可见、可整体删除，但不可编辑——
P5 的编辑器把这个 span 变成原子节点。
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from ..config import settings
from ..contracts.doc_model import Block, DocModel, Segment
from ..report_spec import SECTION_TITLE, SUB_TITLE, chapter_label, section_label, sub_label
from .inline import segment_marks
from .numbering import Numbering

_THEME_FALLBACK = {
    "font": {"zh": ["Microsoft YaHei", "SimSun"]},
    "size": {"body": 10.5, "lead": 10.5, "h1": 16, "h2": 12, "caption": 9, "table": 9},
    "color": {"ink": "#1a365d", "accent": "#2b6cb0", "muted": "#5b6b7f", "line": "#cbd5e0", "soft": "#f7fafc", "warn": "#b45309"},
    "draft_mark": "草稿 · 待审",
}


def load_theme() -> dict:
    base = Path(settings.TYPST_TEMPLATE_DIR)
    if not base.is_absolute():
        base = Path.cwd() / base
    path = base / "theme.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return _THEME_FALLBACK


def _css(theme: dict) -> str:
    font = (theme.get("font") or {}).get("zh") or ["Microsoft YaHei"]
    size = theme.get("size") or {}
    color = theme.get("color") or {}
    body_pt = size.get("body", 10.5)
    h1_pt = size.get("h1", 16)
    h2_pt = size.get("h2", 12)
    cap_pt = size.get("caption", 9)
    tab_pt = size.get("table", 9)
    ink = color.get("ink", "#1a365d")
    accent = color.get("accent", "#2b6cb0")
    muted = color.get("muted", "#5b6b7f")
    line = color.get("line", "#cbd5e0")
    warn = color.get("warn", "#b45309")
    font_stack = ", ".join(f'"{f}"' for f in font)
    return f"""
    :root {{
      --ink: {ink}; --accent: {accent}; --muted: {muted}; --line: {line}; --warn: {warn};
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; background: #eef2f7; color: #1f2937;
      font-family: {font_stack}, "PingFang SC", serif;
      font-size: {body_pt}pt; line-height: 1.78;
    }}
    .viewport {{ padding: 28px 0 60px; }}
    .page {{
      width: 16.6cm; margin: 0 auto; background: #fff; padding: 1.1cm 0;
      position: relative; box-shadow: 0 1px 10px rgba(18,38,63,.10);
    }}
    .watermark {{
      position: fixed; inset: 0; display: flex; align-items: center; justify-content: center;
      pointer-events: none; z-index: 40;
    }}
    .watermark span {{
      transform: rotate(-28deg); font-size: 58pt; letter-spacing: .18em;
      color: rgba(26,54,93,.09); font-weight: 700; white-space: nowrap;
    }}
    .content {{ position: relative; z-index: 1; }}
    .cover {{ text-align: center; padding: 3.2cm 0 1.2cm; }}
    .cover .kicker {{ color: var(--accent); letter-spacing: .25em; font-size: 9pt; }}
    .cover h1 {{ font-size: 24pt; margin: .5em 0 .35em; color: var(--ink); }}
    .cover .subtitle {{ color: var(--muted); font-size: 11.5pt; margin-bottom: 1.4cm; }}
    .cover .meta {{ display: inline-block; text-align: left; border-top: 1.4pt solid var(--ink);
                    border-bottom: 1.4pt solid var(--ink); padding: .5em 1.6em; }}
    .cover .meta div {{ margin: .18em 0; font-size: 10pt; }}
    .cover .meta b {{ display: inline-block; width: 3.2em; color: var(--muted); font-weight: 400; }}
    .badge {{ display: inline-block; margin-top: 1cm; padding: .28em .9em; border: 1pt solid var(--warn);
              color: var(--warn); font-weight: 700; font-size: 10pt; border-radius: 3px; }}
    h1.chapter {{ font-size: {h1_pt}pt; color: var(--ink); margin: 0 0 .5em;
                  border-bottom: 1.1pt solid var(--ink); padding-bottom: .28em; }}
    h2.section {{ font-size: {h2_pt}pt; color: var(--accent); margin: 1.1em 0 .4em; }}
    p.lead {{ border-left: 2.5pt solid var(--accent); padding-left: 10pt; color: #33465c; margin: .8em 0; }}
    p.body {{ text-indent: 2em; text-align: justify; margin: .55em 0; }}
    blockquote {{ margin: .8em 0; padding: 9pt; background: #fff7ed; border-left: 3pt solid var(--warn);
                  font-size: 9pt; color: #4b3a2a; }}
    .chip {{
      display: inline-block; padding: 0 3px; border-radius: 3px;
      background: #eef4ff; border: 1px solid #d5e3f7; border-left: 2px solid #93b8e0;
      color: #123a63; font-variant-numeric: tabular-nums; cursor: default; user-select: none;
    }}
    .chip::after {{
      content: ""; display: inline-block; width: 5px; height: 5px; border-radius: 50%;
      background: #93b8e0; margin-left: 4px; vertical-align: middle; opacity: .85;
    }}
    a.xref {{ color: var(--accent); text-decoration: none; border-bottom: 1px dashed var(--accent); }}
    table.three-line {{ width: 100%; border-collapse: collapse; font-size: {tab_pt}pt; margin: .6em 0 1em; }}
    table.three-line caption {{ caption-side: top; text-align: center; font-weight: 700;
                                color: var(--ink); padding-bottom: 4pt; }}
    table.three-line th {{ text-align: left; padding: 4.5pt 6pt; border-top: 1.1pt solid var(--ink);
                           border-bottom: .5pt solid var(--ink); }}
    table.three-line td {{ padding: 4.5pt 6pt; border-bottom: .3pt solid #e8eef5; }}
    table.three-line tr:last-child td {{ border-bottom: 1.1pt solid var(--ink); }}
    table.three-line td.right, table.three-line th.right {{ text-align: right; font-variant-numeric: tabular-nums; }}
    figure {{ margin: 1em 0; text-align: center; }}
    figure img {{ max-width: 88%; }}
    figure figcaption {{ font-size: {cap_pt}pt; color: var(--muted); margin-top: 4pt; }}
    .toc {{ margin: 1.2cm 0; }}
    .toc h2 {{ font-size: {h1_pt}pt; color: var(--ink); border-bottom: 1.1pt solid var(--ink); padding-bottom: .28em; }}
    .toc ol {{ list-style: none; padding: 0; margin: .8em 0 0; }}
    .toc li {{ display: flex; gap: 8px; font-size: 10pt; padding: .28em 0; }}
    .toc li .dots {{ flex: 1; border-bottom: 1px dotted var(--line); transform: translateY(-4px); }}
    [data-block-id] {{ position: relative; }}
    [data-block-id].flash {{ outline: 2px solid #2b6cb0; outline-offset: 4px; }}
    """


def _chip_html(seg: Segment, data: dict | None) -> str:
    ref = seg.ref or ""
    field = seg.field or ""
    namespace = seg.ns or "mr"
    value = "—"
    if data:
        if namespace == "mr":
            entry = (data.get("model", {}).get(ref) or {}).get(field)
        elif namespace == "case":
            entry = (data.get("case", {}).get(ref) or {}).get(field)
        elif namespace == "snap":
            entry = (data.get("snap", {}).get(ref) or {}).get(field)
        elif namespace == "fact":
            entry = data.get("facts", {}).get(ref)
        elif namespace == "static":
            entry = data.get("static", {}).get(ref)
        elif namespace == "ctx":
            entry = (data.get("ctx", {}).get(ref) or {}).get(field)
        else:
            entry = None
        if isinstance(entry, dict):
            value = entry.get("display_num" if seg.fmt == "num" else "display") or "—"

    full_ref = f"{namespace}:{ref}" + (f".{field}" if field else "")
    return (
        f'<span class="chip" data-ref="{html.escape(full_ref)}" '
        f'data-fmt="{seg.fmt}" title="数值受治理，不可编辑">{html.escape(value)}</span>'
    )


def _segment_html(seg: Segment, data: dict | None, numbering: Numbering) -> str:
    if seg.t == "text":
        body = html.escape(seg.v or "")
        bold, italic = segment_marks(seg)
        if italic:
            body = f"<em>{body}</em>"
        if bold:
            body = f"<strong>{body}</strong>"
        return body
    if seg.t == "value":
        return _chip_html(seg, data)
    if seg.t == "ref" and seg.kind and seg.target:
        label = numbering.label(seg.kind, seg.target) or f"[未解析:{seg.target}]"
        return (
            f'<a class="xref" data-kind="{seg.kind}" data-target="{html.escape(seg.target)}" '
            f'href="#blk-{html.escape(seg.target)}">{html.escape(label)}</a>'
        )
    return ""


def _segments_html(segments: list[Segment], data: dict | None, numbering: Numbering) -> str:
    return "".join(_segment_html(seg, data, numbering) for seg in segments)


def _block_attrs(block: Block, pages: dict[str, int] | None) -> str:
    attrs = [
        f'data-block-id="{block.block_id}"',
        f'data-block-type="{block.type}"',
        f'data-chapter="{block.chapter_id}"',
    ]
    if block.claim_id:
        attrs.append(f'data-claim-id="{block.claim_id}"')
    if block.owner_claim_id and block.type == "table":
        attrs.append(f'data-owner-claim="{block.owner_claim_id}"')
    if pages and block.block_id in pages:
        attrs.append(f'data-page="{pages[block.block_id]}"')
    return " ".join(attrs)


def _table_html(block: Block, data: dict | None, numbering: Numbering) -> str:
    head = "".join(
        f'<th class="{col.align}">{html.escape(col.label)}</th>' for col in block.columns
    )
    rows = []
    for row in block.rows:
        cells = "".join(
            f'<td class="{col.align}">{_segments_html(row.cells.get(col.key) or [], data, numbering)}</td>'
            for col in block.columns
        )
        rows.append(f"<tr>{cells}</tr>")
    caption = f"{block.number} {block.caption}" if block.number else (block.caption or "")
    return (
        f"<table class=\"three-line\"><caption>{html.escape(caption)}</caption>"
        f"<thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"
    )


def _figure_html(block: Block) -> str:
    caption = f"{block.number} {block.figure_caption or ''}" if block.number else (block.figure_caption or "")
    src = html.escape(block.src or "")
    return (
        f'<figure><img src="{src}" alt="{html.escape(block.figure_caption or "")}" '
        f'data-chart-id="{html.escape(block.chart_id or "")}">'
        f"<figcaption>{html.escape(caption)}</figcaption></figure>"
    )


def render_edit_html(
    doc: DocModel,
    data: dict | None = None,
    *,
    draft: bool = True,
    pages: dict[str, int] | None = None,
    title: str = "衍生品风险管理方案报告",
) -> str:
    """整份文档 → 可编辑 HTML（近似排版）。"""
    theme = load_theme()
    numbering = Numbering(labels=dict(doc.numbering))
    subtitle = doc.subtitle or f"{doc.underlying}价格风险的对冲策略评估"

    chapters = [b for b in doc.blocks if b.type == "chapter"]
    toc_items = []
    for block in chapters:
        title_text = block.segments[0].v if block.segments else block.chapter_id
        page = pages.get(block.block_id) if pages else None
        toc_items.append(
            f'<li><span>{html.escape(chapter_label(block.chapter_id))}　{html.escape(title_text or "")}</span>'
            f'<span class="dots"></span><span>{page if page else ""}</span></li>'
        )

    body_parts: list[str] = []
    current_section: str | None = None
    current_sub: str | None = None
    for block in doc.blocks:
        attrs = _block_attrs(block, pages)
        if block.type == "chapter":
            current_section = None
            current_sub = None
            title_text = block.segments[0].v if block.segments else block.chapter_id
            body_parts.append(
                f'<section {attrs}><h1 class="chapter">{html.escape(chapter_label(block.chapter_id))}　'
                f"{html.escape(title_text or '')}</h1>"
            )
            continue

        if block.type == "paragraph":
            prefix = ""
            if block.section_id and block.section_id != current_section:
                current_section = block.section_id
                current_sub = None
                label = section_label(block.section_id)
                title = SECTION_TITLE.get(block.section_id, "")
                prefix += f'<h2 class="section">{html.escape(label)}　{html.escape(title)}</h2>'
            if block.sub_id and block.sub_id != current_sub:
                current_sub = block.sub_id
                label = sub_label(block.sub_id)
                title = SUB_TITLE.get(block.sub_id, "")
                prefix += f'<h3 class="subsection">{html.escape(label)}　{html.escape(title)}</h3>'
            if not block.section_id and block.subsection and block.subsection != current_section:
                current_section = block.subsection
                prefix += f'<h2 class="section">{html.escape(block.subsection)}</h2>'
            inner = _segments_html(block.segments, data, numbering)
            cls = "lead" if block.role == "lead" else "body"
            tag = "blockquote" if block.role == "quote" else f'p class="{cls}"'
            close = "blockquote" if block.role == "quote" else "p"
            body_parts.append(f"{prefix}<div {attrs}><{tag}>{inner}</{close}></div>")
            continue

        if block.type == "table":
            body_parts.append(f"<div {attrs}>{_table_html(block, data, numbering)}</div>")
            continue

        if block.type == "figure":
            body_parts.append(f"<div {attrs}>{_figure_html(block)}</div>")
            continue

    watermark = f'<div class="watermark"><span>{html.escape(str(theme.get("draft_mark", "草稿 · 待审")))}</span></div>' if draft else ""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>{html.escape(title)} · 编辑视图</title>
<style>{_css(theme)}</style>
</head>
<body>
{watermark}
<div class="viewport">
  <div class="page">
    <div class="cover" data-block-id="COVER" data-block-type="cover">
      <div class="kicker">DERIVATIVE RISK MANAGEMENT REPORT</div>
      <h1>{html.escape(title)}</h1>
      <div class="subtitle">{html.escape(subtitle)}</div>
      <div class="meta">
        <div><b>企业</b>{html.escape(doc.company)}</div>
        <div><b>任务</b>{html.escape(doc.task_id)}</div>
        <div><b>日期</b>{html.escape(doc.report_date)}</div>
      </div>
      <div class="badge">{html.escape(str(theme.get("draft_mark", "草稿 · 待审")))}</div>
    </div>
    <div class="toc">
      <h2>目　录</h2>
      <ol>{''.join(toc_items)}</ol>
    </div>
    <div class="content">
      {''.join(body_parts)}
    </div>
  </div>
</div>
</body>
</html>"""


def write_edit_view(
    doc: DocModel,
    data: dict | None,
    out_path: Path,
    *,
    draft: bool = True,
    pages: dict[str, int] | None = None,
) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        render_edit_html(doc, data, draft=draft, pages=pages), encoding="utf-8"
    )
    return out_path
