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
from ..report_spec import (
    REPORT_EDITION_LITE,
    SECTION_TITLE,
    SUB_TITLE,
    chapter_label,
    edition_index,
    normalize_edition,
    section_label,
    section_label_for,
    sub_label,
    sub_label_for,
)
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
        f'id="blk-{block.block_id}"',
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


def _css_lite() -> str:
    """精炼版编辑视图样式：与 PDF / HTML 预览保持同一套系统蓝视觉，同时保留编辑钩子。"""
    return """
    body { background: #e9eff6; font-family: "Microsoft YaHei","PingFang SC","Noto Sans CJK SC","Source Han Sans SC",sans-serif; }
    .viewport { padding: 26px 16px 60px; }
    .page { width: auto; max-width: 1000px; margin: 0 auto; padding: 0; background: #fff;
            border-radius: 14px; overflow: hidden; box-shadow: 0 22px 60px rgba(18,58,99,.12); }
    .content { padding: 34px 58px 46px; }
    .cover.lite-cover {
      position: relative; overflow: hidden; text-align: left; color: #fff;
      padding: 40px 58px 32px;
      background: linear-gradient(155deg,#082746 0%,#0f3459 38%,#174f87 76%,#1b5e9e 100%);
    }
    .cover.lite-cover::before,.cover.lite-cover::after{content:"";position:absolute;border-radius:50%;pointer-events:none;}
    .cover.lite-cover::before{width:460px;height:460px;right:-150px;top:-190px;border:1px solid rgba(255,255,255,.16);}
    .cover.lite-cover::after{width:300px;height:300px;right:-70px;top:-110px;border:1px solid rgba(255,255,255,.10);}
    .lite-cover .cover-top{display:flex;justify-content:space-between;align-items:center;position:relative;z-index:2;}
    .lite-cover .brand{font-size:12px;letter-spacing:.16em;font-weight:700;color:#cfe3f6;}
    .lite-cover .tag{font-size:12px;font-weight:600;color:#d8ebfb;border:1px solid rgba(173,209,241,.55);
      background:rgba(255,255,255,.08);border-radius:999px;padding:4px 14px;letter-spacing:.04em;}
    .lite-cover .cover-rule{height:2px;background:linear-gradient(90deg,#7db7e8,rgba(125,183,232,.15));margin:16px 0 0;position:relative;z-index:2;}
    .lite-cover .cover-main{position:relative;z-index:2;padding-top:38px;}
    .lite-cover .eyebrow{font-size:13px;letter-spacing:.14em;color:#9cc9ef;font-weight:600;margin-bottom:12px;}
    .lite-cover h1{font-size:34px;line-height:1.34;margin:0 0 12px;font-weight:700;letter-spacing:.01em;color:#fff;}
    .lite-cover .subtitle{color:#c7dcee;font-size:14.5px;margin:0 0 24px;}
    .lite-cover .hero-card{background:rgba(255,255,255,.085);border:1px solid rgba(173,209,241,.22);
      border-left:4px solid #7db7e8;border-radius:10px;padding:17px 21px;max-width:780px;}
    .lite-cover .hero-top{display:flex;justify-content:space-between;font-size:12px;color:#a9c8e4;letter-spacing:.06em;margin-bottom:10px;}
    .lite-cover .hero-label{font-size:12.5px;color:#a9c8e4;margin-bottom:4px;}
    .lite-cover .hero-val{font-size:20px;font-weight:700;color:#fff;line-height:1.5;}
    .lite-cover .hero-div{height:1px;background:rgba(173,209,241,.22);margin:13px 0 11px;}
    .lite-cover .band-row{display:flex;align-items:baseline;gap:16px;flex-wrap:wrap;}
    .lite-cover .band-label{font-size:12.5px;color:#a9c8e4;min-width:72px;}
    .lite-cover .band-val{font-size:19px;font-weight:700;color:#d9ecff;}
    .lite-cover .stat-grid{display:grid;grid-template-columns:0.8fr 2fr;gap:12px;margin-top:14px;max-width:780px;}
    .lite-cover .stat{background:rgba(255,255,255,.07);border:1px solid rgba(173,209,241,.18);border-radius:8px;padding:10px 15px;}
    .lite-cover .stat span{display:block;font-size:11.5px;color:#a9c8e4;margin-bottom:3px;}
    .lite-cover .stat b{font-size:13.5px;color:#f2f8fe;font-weight:600;line-height:1.6;}
    .lite-cover .cover-meta{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px 30px;max-width:780px;margin-top:17px;}
    .lite-cover .cover-meta div{display:flex;gap:12px;font-size:12.5px;align-items:baseline;margin:0;}
    .lite-cover .cover-meta span{color:#9db8d1;min-width:62px;display:inline;}
    .lite-cover .cover-meta b{color:#eaf4fd;font-weight:600;display:inline;width:auto;}
    .lite-cover .cover-foot{margin-top:28px;padding-top:13px;border-top:1px solid rgba(255,255,255,.16);
      display:flex;justify-content:space-between;gap:24px;align-items:flex-end;position:relative;z-index:2;}
    .lite-cover .cover-foot p{margin:0;font-size:11.5px;color:#a9c4d9;line-height:1.7;max-width:640px;text-indent:0;}
    .lite-cover .ids{font-size:11.5px;color:#a9bfd4;white-space:nowrap;}
    .lite-cover .sim{display:inline-block;margin-top:8px;font-size:11px;color:#cfe6fa;
      background:rgba(125,183,232,.14);border:1px solid rgba(173,209,241,.3);border-radius:999px;padding:2px 11px;}
    .toc.lite-toc { background: #f4f8fc; border: 1px solid #d9e4ef; border-radius: 12px; padding: 22px 26px 18px; margin: 26px 0 10px; }
    .toc.lite-toc h2 { font-size: 18px; color: #123a63; letter-spacing: .06em; border-bottom: 1px solid #d9e4ef; padding-bottom: 9px; margin: 0 0 12px; }
    .toc.lite-toc .toc-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 30px; }
    .toc.lite-toc .toc-item { display: flex; gap: 10px; align-items: flex-start; padding: 3px 0; }
    .toc.lite-toc .toc-no { flex: 0 0 24px; height: 20px; line-height: 20px; text-align: center; background: #1b5e9e; color: #fff;
      border-radius: 4px; font-size: 11.5px; font-weight: 700; margin-top: 3px; }
    .toc.lite-toc .toc-body { min-width: 0; flex: 1; }
    .toc.lite-toc .ch { color: #16324f; font-weight: 700; font-size: 14px; }
    .toc.lite-toc .toc-subs { margin-top: 1px; display: flex; flex-wrap: wrap; gap: 2px 12px; font-size: 12.5px; color: #6b7c8f; }
    .toc.lite-toc .toc-page { color: #1b5e9e; font-weight: 700; font-size: 12.5px; min-width: 18px; text-align: right; }
    section[data-block-type="chapter"] { margin-top: 38px; }
    .chap-head { display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 2px solid #1b5e9e; padding-bottom: 10px; margin-bottom: 16px; }
    .chap-kicker { font-size: 11.5px; letter-spacing: .12em; color: #3e86c9; font-weight: 700; margin-bottom: 4px; }
    h1.chapter { border: none; padding: 0; margin: 0; font-size: 25px; line-height: 1.35; color: #123a63; }
    .chap-no { font-size: 46px; line-height: 1; font-weight: 800; color: #e1edf8; letter-spacing: -.02em; }
    h2.section { display: flex; align-items: center; gap: 9px; font-size: 16.5px; font-weight: 700; color: #123a63; margin: 24px 0 9px; }
    h2.section::before { content: ""; width: 4px; height: 15px; border-radius: 2px; background: #3e86c9; flex: 0 0 auto; }
    h3.subsection { font-size: 14.5px; font-weight: 700; color: #1b5e9e; margin: 16px 0 6px; }
    p.lead { border: 1px solid #dbe8f5; border-left: 3px solid #3e86c9; background: #f4f8fc; border-radius: 8px;
      padding: 12px 16px; color: #35536f; font-size: 13.8px; line-height: 1.88; margin: 6px 0 15px; text-indent: 0; }
    p.body { text-indent: 2em; text-align: justify; margin: 0 0 13px; line-height: 1.92; color: #243a52; font-size: 14.6px; }
    p.body:last-child { margin-bottom: 0; }
    blockquote { margin: 18px 0 8px; padding: 12px 15px; background: #f5f8fc; border: 1px solid #d9e4ef; border-left: 3px solid #9fb2c5;
      border-radius: 8px; font-size: 12.6px; color: #6b7c8f; line-height: 1.84; text-indent: 0; }
    .block-cap { display: flex; align-items: center; gap: 8px; margin: 18px 0 7px; }
    .block-cap .sq { width: 8px; height: 8px; background: #3e86c9; border-radius: 2px; }
    .block-cap .no { color: #1b5e9e; font-weight: 700; font-size: 13px; }
    .block-cap .ttl { color: #16324f; font-weight: 600; font-size: 13px; }
    .tbl-wrap { border: 1px solid #d9e4ef; border-radius: 9px; overflow: hidden; background: #fff; }
    table.lite-table { width: 100%; border-collapse: collapse; font-size: 12.8px; }
    table.lite-table thead th { background: #1b5e9e; color: #fff; font-weight: 600; padding: 8px 11px; text-align: left; border: none; }
    table.lite-table tbody td { padding: 8px 11px; border-top: 1px solid #e7eff6; border-bottom: none; color: #243a52; line-height: 1.62; vertical-align: top; }
    table.lite-table tbody tr:nth-child(even) { background: #f6f9fd; }
    table.lite-table td.right, table.lite-table th.right { text-align: right; font-variant-numeric: tabular-nums; }
    table.lite-table td.center, table.lite-table th.center { text-align: center; }
    table.lite-table.kpi tbody td { font-size: 13.2px; }
    table.lite-table.kpi tbody td.kpi-val .chip { color: #123a63; font-weight: 700; }
    figure { margin: 0; text-align: left; }
    .lite-figure .fig-box { border: 1px solid #d9e4ef; border-radius: 9px; background: #fff; padding: 12px 12px 6px; box-shadow: 0 8px 22px rgba(18,58,99,.05); }
    .lite-figure .fig-box img { max-width: 100%; width: 100%; height: auto; display: block; }
    .lite-figure figcaption { display: none; }
    @media (max-width: 760px) {
      .cover.lite-cover { padding: 24px 18px 22px; }
      .lite-cover .cover-top { flex-wrap: wrap; gap: 8px; }
      .lite-cover h1 { font-size: 24px; }
      .lite-cover .stat-grid, .lite-cover .cover-meta { grid-template-columns: 1fr; }
      .content { padding: 24px 18px 32px; }
      .toc.lite-toc .toc-grid { grid-template-columns: 1fr; }
      .tbl-wrap { overflow-x: auto; }
      table.lite-table { font-size: 11.4px; }
    }
    """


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


def _lite_table_html(block: Block, data: dict | None, numbering: Numbering) -> str:
    kpi = getattr(block, "table_id", "") == "lite_tab_s01_kpi"
    head = "".join(
        f'<th class="{col.align}">{html.escape(col.label)}</th>' for col in block.columns
    )
    rows = []
    for row in block.rows:
        cells = []
        for ci, col in enumerate(block.columns):
            extra = " kpi-val" if (kpi and ci == 1) else ""
            cells.append(
                f'<td class="{col.align}{extra}">'
                f'{_segments_html(row.cells.get(col.key) or [], data, numbering)}</td>'
            )
        rows.append(f"<tr>{''.join(cells)}</tr>")
    cls = "lite-table kpi" if kpi else "lite-table"
    return (
        f'<div class="block-cap"><span class="sq"></span>'
        f'<span class="no">{html.escape(block.number or "")}</span>'
        f'<span class="ttl">{html.escape(block.caption or "")}</span></div>'
        f'<div class="tbl-wrap"><table class="{cls}"><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _lite_figure_html(block: Block) -> str:
    src = html.escape(block.src or "")
    return (
        f'<figure class="lite-figure">'
        f'<div class="block-cap"><span class="sq"></span>'
        f'<span class="no">{html.escape(block.number or "")}</span>'
        f'<span class="ttl">{html.escape(block.figure_caption or "")}</span></div>'
        f'<div class="fig-box"><img src="{src}" alt="{html.escape(block.figure_caption or "")}" '
        f'data-chart-id="{html.escape(block.chart_id or "")}"></div>'
        f'<figcaption>{html.escape((block.number or "") + " " + (block.figure_caption or ""))}</figcaption>'
        f"</figure>"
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
    _edition = normalize_edition(getattr(doc, "report_edition", "detailed"))
    _index = edition_index(_edition)
    _is_lite = _edition == REPORT_EDITION_LITE

    chapters = [b for b in doc.blocks if b.type == "chapter"]
    chapter_titles: dict[str, str] = {}
    chapter_numbers: dict[str, str] = {}
    seq = 0
    for block in chapters:
        cid = block.chapter_id or ""
        seq += 1
        chapter_titles[cid] = block.segments[0].v if block.segments else cid
        num = _index["seq"].get(cid)
        chapter_numbers[cid] = f"{int(num):02d}" if isinstance(num, int) else f"{seq:02d}"

    toc_items = []
    if _is_lite:
        present_sections = {b.section_id for b in doc.blocks if b.section_id}
        for block in chapters:
            cid = block.chapter_id or ""
            page = pages.get(block.block_id) if pages else None
            shown = str(max(int(page) - 2, 1)) if page else ""
            subs_html = ""
            for ch_spec in _index["spec"]:
                if ch_spec.chapter_id != cid:
                    continue
                subs_html = "".join(
                    f'<span>{html.escape(s.key)} {html.escape(_index["section_titles"].get(f"{cid}.{s.key.split(".")[-1]}", s.title))}</span>'
                    for s in ch_spec.sections
                    if f"{cid}.{s.key.split('.')[-1]}" in present_sections
                )
            toc_items.append(
                f'<div class="toc-item"><div class="toc-no">{chapter_numbers[cid]}</div>'
                f'<div class="toc-body"><span class="ch">{html.escape(chapter_titles[cid] or "")}</span>'
                f'<div class="toc-subs">{subs_html}</div></div>'
                f'<span class="toc-page">{shown}</span></div>'
            )
        toc_html = (
            '<div class="toc lite-toc"><h2>目　录</h2>'
            f'<div class="toc-grid">{"".join(toc_items)}</div></div>'
        )
    else:
        for block in chapters:
            title_text = block.segments[0].v if block.segments else block.chapter_id
            page = pages.get(block.block_id) if pages else None
            toc_items.append(
                f'<li><span>{html.escape(chapter_label(block.chapter_id))}　{html.escape(title_text or "")}</span>'
                f'<span class="dots"></span><span>{page if page else ""}</span></li>'
            )
        toc_html = f'<div class="toc"><h2>目　录</h2><ol>{"".join(toc_items)}</ol></div>'

    body_parts: list[str] = []
    current_section: str | None = None
    current_sub: str | None = None
    _lite_chapter_open = False
    for block in doc.blocks:
        attrs = _block_attrs(block, pages)
        if block.type == "chapter":
            current_section = None
            current_sub = None
            title_text = block.segments[0].v if block.segments else block.chapter_id
            if _is_lite:
                if _lite_chapter_open:
                    body_parts.append("</section>")
                _lite_chapter_open = True
                cid = block.chapter_id or ""
                num = chapter_numbers.get(cid, "01")
                body_parts.append(
                    f'<section {attrs}><div class="chap-head"><div>'
                    f'<div class="chap-kicker">第 {int(num)} 章 / 共 {len(chapters)} 章</div>'
                    f'<h1 class="chapter">{html.escape(title_text or "")}</h1></div>'
                    f'<div class="chap-no">{num}</div></div>'
                )
            else:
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
                label = section_label_for(block.section_id, _edition) if _is_lite else section_label(block.section_id)
                sec_title = _index["section_titles"].get(block.section_id, "")
                prefix += f'<h2 class="section">{html.escape(label)}　{html.escape(sec_title)}</h2>'
            if block.sub_id and block.sub_id != current_sub:
                current_sub = block.sub_id
                label = sub_label_for(block.sub_id, _edition) if _is_lite else sub_label(block.sub_id)
                sub_title = _index["sub_titles"].get(block.sub_id, "")
                prefix += f'<h3 class="subsection">{html.escape(label)}　{html.escape(sub_title)}</h3>'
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
            inner_tbl = _lite_table_html(block, data, numbering) if _is_lite else _table_html(block, data, numbering)
            body_parts.append(f"<div {attrs}>{inner_tbl}</div>")
            continue

        if block.type == "figure":
            inner_fig = _lite_figure_html(block) if _is_lite else _figure_html(block)
            body_parts.append(f"<div {attrs}>{inner_fig}</div>")
            continue

    if _is_lite and _lite_chapter_open:
        body_parts.append("</section>")

    watermark = f'<div class="watermark"><span>{html.escape(str(theme.get("draft_mark", "草稿 · 待审")))}</span></div>' if draft else ""

    if _is_lite:
        cover = {item.label: _segments_html(item.segments, data, numbering) for item in (doc.cover_items or [])}
        sub = doc.subtitle or f"{doc.company} · {doc.underlying}价格风险管理方案（精炼版）"
        if " · " in sub:
            short_name, theme_title = sub.split(" · ", 1)
        else:
            short_name, theme_title = doc.company, sub
        theme_title = theme_title.replace("（精炼版）", "").strip() or f"{doc.underlying}价格风险管理方案"
        short_name = short_name.strip() or doc.company
        hero_label = next((k for k in ("主推结构", "主推方案") if k in cover), "")
        if not hero_label and cover:
            hero_label = next(iter(cover))
        hero_value = cover.get(hero_label, "—")
        band_label = next((k for k in cover if "有效" in k and k.endswith("带")), "有效成本带")
        band_value = cover.get(band_label, "—")
        stat_labels = [k for k in ("月采购敞口", "标的与期初价") if k in cover]
        used = {hero_label, band_label, *stat_labels, "方案日期", "出品方", "数据口径"}
        for k in cover:
            if k not in used:
                stat_labels.append(k)
                used.add(k)
        simulated = doc.report_type in ("SYNTHETIC_FUTURES", "SYNTHETIC_MULTIBATCH")
        meta_pairs = [
            ("方案日期", cover.get("方案日期", html.escape(doc.report_date))),
            ("出品方", cover.get("出品方", "DerivReport · 风险管理报告模块")),
            ("数据口径", cover.get("数据口径", "合成数据演练" if simulated else "模型测算与情景推演")),
            ("任务编号", html.escape(doc.task_id)),
        ]
        stats_html = "".join(
            f'<div class="stat"><span>{html.escape(k)}</span><b>{cover[k]}</b></div>' for k in stat_labels
        )
        meta_html = "".join(
            f"<div><span>{html.escape(k)}</span><b>{v}</b></div>" for k, v in meta_pairs
        )
        cover_note = (
            "本报告基于风险案例与衍生品测算数据自动生成，全部金额、数量、合约与价格路径均为模拟假设，"
            "结论止于方案评估，不构成任何投资或交易建议，不得据以作出真实决策。"
            if simulated
            else "本报告基于风险案例与衍生品测算数据自动生成，结论止于方案评估，"
            "不构成任何投资或交易建议，不得据以作出真实决策。"
        )
        sim_pill = (
            "合成数据演练 · 不用于交易或记账"
            if simulated
            else "精炼版 · 仅供内部风险管理决策使用"
        )
        cover_html = f"""
    <div class="cover lite-cover" data-block-id="COVER" data-block-type="cover">
      <div class="cover-top">
        <span class="brand">DERIVREPORT · 风险管理报告</span>
        <span class="tag">{html.escape(title)} · 精炼版</span>
      </div>
      <div class="cover-rule"></div>
      <div class="cover-main">
        <div class="eyebrow">企业商品价格风险管理方案</div>
        <h1>{html.escape(short_name)}<br>{html.escape(theme_title)}</h1>
        <div class="subtitle">{html.escape(doc.company)} · 估值日 {html.escape(doc.report_date)}</div>
        <div class="hero-card">
          <div class="hero-top"><span>方案要素卡</span><span>{"合成数据演练" if simulated else "模型测算"}</span></div>
          <div class="hero-label">{html.escape(hero_label or "主推结构")}</div>
          <div class="hero-val">{hero_value}</div>
          <div class="hero-div"></div>
          <div class="band-row"><span class="band-label">{html.escape(band_label)}</span><span class="band-val">{band_value}</span></div>
        </div>
        <div class="stat-grid">{stats_html}</div>
        <div class="cover-meta">{meta_html}</div>
      </div>
      <div class="cover-foot">
        <div>
          <p>{html.escape(cover_note)}</p>
          <span class="sim">{html.escape(sim_pill)}</span>
        </div>
        <span class="ids">{html.escape(doc.task_id)} · {html.escape(doc.report_date)}</span>
      </div>
    </div>"""
    else:
        cover_html = f"""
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
    </div>"""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>{html.escape(title)} · 编辑视图</title>
<style>{_css(theme)}{_css_lite() if _is_lite else ""}</style>
</head>
<body>
{watermark}
<div class="viewport">
  <div class="page">
{cover_html}
{toc_html}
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
