"""render/lite_html.py：精炼版报告 HTML 预览（与已确认视觉同步）。

与 PDF 同一份 Document Model / data.json：
- 封面方案要素卡取 `doc.cover_items`（数值经 `_lookup` 与 PDF 同源）；
- 8 章 / 10 表 / 3 图由块结构与 LITE_FIGURES 生成；
- 保留 `data-block-id` 等锚点，便于预览与编辑定位。
"""

from __future__ import annotations

import html as _html

from ..contracts.doc_model import Block, DocModel
from ..contracts.logical import LogicalView
from ..report_spec import (
    REPORT_EDITION_LITE,
    edition_index,
    normalize_edition,
    section_label_for,
    sub_label_for,
)
from .html import _escape, _lookup, _number_labels

_CSS = """
:root{
  --ink:#16324f; --primary:#1b5e9e; --deep:#123a63; --mid:#3e86c9;
  --soft:#eaf2fa; --tint:#f4f8fc; --line:#d9e4ef; --muted:#6b7c8f; --body:#243a52;
  --bg:#e9eff6; --card:#ffffff; --coral:#c25a52; --teal:#2c8c76;
}
*{box-sizing:border-box;}
html{scroll-behavior:smooth;}
body{
  margin:0; background:var(--bg); color:var(--body);
  font-family:"Microsoft YaHei","PingFang SC","Noto Sans CJK SC","Source Han Sans SC",-apple-system,"Segoe UI",sans-serif;
  font-size:15px; line-height:1.82; -webkit-font-smoothing:antialiased;
}
.sheet{max-width:1000px;margin:26px auto 60px;background:var(--card);border-radius:16px;
  box-shadow:0 22px 60px rgba(18,58,99,.12);overflow:hidden;}
.cover{
  position:relative; overflow:hidden; color:#fff; padding:42px 62px 34px;
  background:linear-gradient(155deg,#082746 0%,#0f3459 38%,#174f87 76%,#1b5e9e 100%);
}
.cover::before,.cover::after{content:"";position:absolute;border-radius:50%;pointer-events:none;}
.cover::before{width:460px;height:460px;right:-150px;top:-190px;border:1px solid rgba(255,255,255,.16);}
.cover::after{width:300px;height:300px;right:-70px;top:-110px;border:1px solid rgba(255,255,255,.10);}
.cover-top{display:flex;justify-content:space-between;align-items:center;position:relative;z-index:2;}
.brand{font-size:12px;letter-spacing:.16em;font-weight:700;color:#cfe3f6;}
.tag{font-size:12px;font-weight:600;color:#d8ebfb;border:1px solid rgba(173,209,241,.55);
  background:rgba(255,255,255,.08);border-radius:999px;padding:4px 14px;letter-spacing:.04em;}
.cover-rule{height:2px;background:linear-gradient(90deg,#7db7e8,rgba(125,183,232,.15));margin:16px 0 0;position:relative;z-index:2;}
.cover-main{position:relative;z-index:2;padding-top:42px;}
.eyebrow{font-size:13px;letter-spacing:.14em;color:#9cc9ef;font-weight:600;margin-bottom:12px;}
.cover h1{font-size:36px;line-height:1.34;margin:0 0 12px;font-weight:700;letter-spacing:.01em;color:#fff;}
.cover .subtitle{color:#c7dcee;font-size:14.5px;margin:0 0 26px;}
.hero-card{
  background:rgba(255,255,255,.085); border:1px solid rgba(173,209,241,.22);
  border-left:4px solid #7db7e8; border-radius:10px; padding:18px 22px 18px; max-width:780px;
  backdrop-filter:blur(4px);
}
.hero-top{display:flex;justify-content:space-between;font-size:12px;color:#a9c8e4;letter-spacing:.06em;margin-bottom:12px;}
.hero-label{font-size:12.5px;color:#a9c8e4;margin-bottom:4px;}
.hero-val{font-size:21px;font-weight:700;color:#fff;line-height:1.45;}
.hero-div{height:1px;background:rgba(173,209,241,.22);margin:14px 0 12px;}
.band-row{display:flex;align-items:baseline;gap:16px;flex-wrap:wrap;}
.band-label{font-size:12.5px;color:#a9c8e4;min-width:72px;}
.band-val{font-size:20px;font-weight:700;color:#d9ecff;}
.stat-grid{display:grid;grid-template-columns:0.8fr 2fr;gap:12px;margin-top:14px;max-width:780px;}
.stat{background:rgba(255,255,255,.07);border:1px solid rgba(173,209,241,.18);border-radius:8px;padding:11px 16px;}
.stat span{display:block;font-size:11.5px;color:#a9c8e4;margin-bottom:3px;}
.stat b{font-size:13.5px;color:#f2f8fe;font-weight:600;line-height:1.6;}
.cover-meta{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px 30px;max-width:780px;margin-top:18px;}
.cover-meta div{display:flex;gap:12px;font-size:12.5px;align-items:baseline;}
.cover-meta span{color:#9db8d1;min-width:62px;}
.cover-meta b{color:#eaf4fd;font-weight:600;}
.cover-foot{margin-top:30px;padding-top:14px;border-top:1px solid rgba(255,255,255,.16);
  display:flex;justify-content:space-between;gap:24px;align-items:flex-end;position:relative;z-index:2;}
.cover-foot p{margin:0;font-size:11.5px;color:#a9bfd4;line-height:1.7;max-width:640px;}
.cover-foot .ids{font-size:11.5px;color:#a9bfd4;white-space:nowrap;}
.cover-foot .sim{display:inline-block;margin-top:8px;font-size:11px;color:#cfe6fa;
  background:rgba(125,183,232,.14);border:1px solid rgba(173,209,241,.3);border-radius:999px;padding:2px 11px;}
.content{padding:38px 62px 52px;}
.toc{background:var(--tint);border:1px solid var(--line);border-radius:12px;padding:24px 28px 22px;}
.toc-head{display:flex;align-items:baseline;gap:12px;border-bottom:1px solid var(--line);padding-bottom:10px;margin-bottom:14px;}
.toc-head .en{font-size:11px;letter-spacing:.18em;color:var(--mid);font-weight:700;}
.toc-head h2{margin:0;font-size:19px;color:var(--deep);letter-spacing:.06em;}
.toc-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px 34px;}
.toc-item{display:flex;gap:11px;align-items:flex-start;padding:5px 0;}
.toc-no{flex:0 0 24px;height:20px;line-height:20px;text-align:center;background:var(--primary);color:#fff;
  border-radius:4px;font-size:11.5px;font-weight:700;margin-top:3px;}
.toc-body{min-width:0;}
.toc-body a.ch{color:var(--ink);font-weight:700;text-decoration:none;font-size:14px;}
.toc-body a.ch:hover{color:var(--primary);}
.toc-subs{margin-top:2px;display:flex;flex-wrap:wrap;gap:2px 12px;font-size:12.5px;color:var(--muted);}
.toc-subs a{color:var(--muted);text-decoration:none;}
.toc-subs a:hover{color:var(--primary);}
.chapter{margin-top:44px;}
.chap-head{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:2px solid var(--primary);
  padding-bottom:11px;margin-bottom:18px;}
.chap-kicker{font-size:11.5px;letter-spacing:.12em;color:var(--mid);font-weight:700;margin-bottom:4px;}
.chap-head h2{margin:0;font-size:26px;line-height:1.35;color:var(--deep);letter-spacing:.01em;}
.chap-no{font-size:50px;line-height:1;font-weight:800;color:#e1edf8;letter-spacing:-.02em;padding-bottom:2px;}
.sec-head{display:flex;align-items:center;gap:10px;font-size:17px;font-weight:700;color:var(--deep);
  margin:26px 0 10px;scroll-margin-top:20px;}
.sec-head::before{content:"";width:4px;height:16px;border-radius:2px;background:var(--mid);flex:0 0 auto;}
.sub-head{font-size:15px;font-weight:700;color:var(--primary);margin:18px 0 6px;}
.guide{background:var(--tint);border:1px solid #dbe8f5;border-left:3px solid var(--mid);
  border-radius:8px;padding:14px 18px;color:#35536f;font-size:13.8px;line-height:1.88;margin:6px 0 16px;}
.chapter p{margin:0 0 13px;line-height:1.92;color:var(--body);font-size:14.8px;text-align:justify;
  text-indent:2em;}
.chapter p:last-child{margin-bottom:0;}
.legal-note{background:#f5f8fc;border:1px solid var(--line);border-left:3px solid #9fb2c5;
  border-radius:8px;padding:14px 17px 13px;margin:20px 0 8px;}
.legal-note .lab{display:block;font-size:11px;font-weight:700;color:var(--primary);letter-spacing:.12em;margin-bottom:4px;}
.legal-note p{margin:0;font-size:12.8px;color:var(--muted);line-height:1.84;text-indent:0;text-align:justify;}
.block-cap{display:flex;align-items:center;gap:8px;margin:20px 0 8px;}
.block-cap .sq{width:8px;height:8px;background:var(--mid);border-radius:2px;}
.block-cap .no{color:var(--primary);font-weight:700;font-size:13px;}
.block-cap .ttl{color:var(--ink);font-weight:600;font-size:13px;}
.tbl-wrap{border:1px solid var(--line);border-radius:9px;overflow:hidden;background:#fff;}
table{width:100%;border-collapse:collapse;font-size:13px;}
thead th{background:var(--primary);color:#fff;font-weight:600;padding:9px 12px;text-align:left;
  white-space:nowrap;line-height:1.5;}
tbody td{padding:9px 12px;border-top:1px solid #e7eff6;color:var(--body);line-height:1.62;vertical-align:top;}
tbody tr:nth-child(even){background:#f6f9fd;}
tbody tr:hover{background:#eef5fc;}
td.ta-r,th.ta-r{text-align:right;font-variant-numeric:tabular-nums;}
td.ta-c,th.ta-c{text-align:center;}
td.ta-l,th.ta-l{text-align:left;}
td.nowrap{white-space:nowrap;}
table.kpi tbody td{padding:11px 12px;font-size:13.5px;}
table.kpi tbody td:first-child{color:var(--ink);font-weight:500;}
table.kpi tbody td.kpi-val{color:var(--deep);font-weight:700;font-size:14.5px;}
.figure-card{margin:22px 0 24px;}
.fig-box{border:1px solid var(--line);border-radius:9px;background:#fff;padding:14px 14px 8px;
  box-shadow:0 8px 22px rgba(18,58,99,.05);}
.fig-box img{display:block;width:100%;height:auto;}
.doc-footer{margin-top:48px;border-top:1px solid var(--line);padding-top:16px;display:flex;
  justify-content:space-between;gap:20px;flex-wrap:wrap;font-size:12px;color:var(--muted);line-height:1.7;}
.doc-footer .sim-pill{display:inline-block;border:1px solid #c9dcee;background:#f2f7fc;color:var(--primary);
  border-radius:999px;padding:2px 10px;font-size:11.5px;margin-top:6px;}
.back-top{display:block;text-align:right;font-size:12px;color:var(--primary);text-decoration:none;margin-top:6px;}
.val{font-variant-numeric:tabular-nums;}
@media (max-width:760px){
  .cover{padding:26px 20px 24px;}
  .cover-top{flex-wrap:wrap;gap:8px;}
  .brand{font-size:10.5px;letter-spacing:.08em;}
  .tag{font-size:10.5px;padding:3px 10px;white-space:nowrap;}
  .cover-main{padding-top:30px;}
  .cover h1{font-size:25px;}
  .cover .subtitle{font-size:13.5px;}
  .hero-card{padding:15px 16px;}
  .hero-val{font-size:17.5px;}
  .band-val{font-size:17px;}
  .content{padding:26px 20px 36px;}
  .toc-grid{grid-template-columns:1fr;}
  .cover-meta{grid-template-columns:1fr;gap:7px;}
  .stat-grid{grid-template-columns:1fr;}
  .cover-foot{flex-direction:column;align-items:flex-start;gap:10px;}
  .cover-foot .ids{white-space:normal;}
  .chap-no{font-size:38px;}
  .tbl-wrap{overflow-x:auto;-webkit-overflow-scrolling:touch;}
  table{min-width:0;font-size:11.4px;}
  thead th{padding:7px 6px;}
  tbody td{padding:7px 6px;}
  table.kpi tbody td{padding:8px 6px;font-size:11.8px;}
  table.kpi tbody td.kpi-val{font-size:12.6px;}
}
@media (max-width:560px){
  td.nowrap{white-space:normal;}
  thead th{white-space:normal;}
}
@media print{
  @page{size:A4;margin:14mm 12mm;}
  html,body{background:#fff;}
  body{font-size:12px;-webkit-print-color-adjust:exact;print-color-adjust:exact;}
  .sheet{max-width:none;margin:0;border-radius:0;box-shadow:none;overflow:visible;}
  .cover{background:#fff;color:var(--ink);padding:0 0 22px;border-top:6px solid var(--primary-deep);
    border-bottom:2px solid var(--primary-deep);overflow:visible;}
  .cover::before,.cover::after{display:none;}
  .brand{color:var(--deep);} .tag{color:var(--deep);border-color:var(--mid);background:var(--tint);}
  .cover-rule{display:none;}
  .eyebrow{color:var(--primary);} .cover h1{color:var(--deep);font-size:29px;} .cover .subtitle{color:var(--muted);}
  .hero-card{background:var(--tint);border-color:var(--line);border-left-color:var(--primary-mid);}
  .hero-top,.hero-label,.band-label{color:var(--muted);} .hero-val{color:var(--deep);} .band-val{color:var(--primary);}
  .hero-div{background:var(--line);}
  .stat{background:#fff;border-color:var(--line);} .stat span{color:var(--muted);} .stat b{color:var(--ink);}
  .cover-meta span{color:var(--muted);} .cover-meta b{color:var(--ink);}
  .cover-foot{border-top-color:var(--line);} .cover-foot p,.cover-foot .ids{color:var(--muted);}
  .cover-foot .sim{color:var(--primary);background:var(--tint);border-color:#c9dcee;}
  .content{padding:0;}
  .toc{break-after:page;page-break-after:always;}
  .chapter{break-before:page;page-break-before:always;margin-top:0;}
  .chapter:first-of-type{break-before:auto;page-break-before:auto;}
  .tbl-wrap,.figure-card,.legal-note,.guide{break-inside:avoid;page-break-inside:avoid;}
  thead{display:table-header-group;}
  tr{break-inside:avoid;page-break-inside:avoid;}
  a{color:inherit;text-decoration:none;}
  .back-top{display:none;}
}
"""


def _esc_attr(text: str) -> str:
    return _html.escape(text or "", quote=True)


def _seg_html(segments, data: dict, labels: dict[str, str]) -> str:
    """段落/单元格渲染：文本转义；数值走 data 查找（与 PDF 同源）；引用走编号账本。"""
    from .inline import segment_marks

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
            parts.append(f'<span class="val">{_escape(_lookup(data, seg))}</span>')
        elif seg.t == "ref":
            label = labels.get(seg.target or "", seg.target or "")
            parts.append(f'<span class="ref">{_escape(label)}</span>')
    return "".join(parts)


def _plain_value(segments, data: dict, labels: dict[str, str]) -> str:
    return _seg_html(segments, data, labels)


def render_lite_report_html(view: LogicalView, doc: DocModel, data: dict, task_id: str) -> str:
    edition = REPORT_EDITION_LITE
    index = edition_index(edition)
    labels = _number_labels(doc)
    company = doc.company
    report_date = doc.report_date
    simulated = doc.report_type in ("SYNTHETIC_FUTURES", "SYNTHETIC_MULTIBATCH")

    # ---------- 封面数据：来自 doc.cover_items（数值与 PDF 同源）
    cover = {item.label: _plain_value(item.segments, data, labels) for item in (doc.cover_items or [])}
    sub = doc.subtitle or f"{company} · {doc.underlying}价格风险管理方案（精炼版）"
    if " · " in sub:
        short_name, theme = sub.split(" · ", 1)
    else:
        short_name, theme = company, sub
    theme = theme.replace("（精炼版）", "").strip() or f"{doc.underlying}价格风险管理方案"
    short_name = short_name.strip() or company

    hero_label = next((k for k in ("主推结构", "主推方案") if k in cover), "")
    if not hero_label and cover:
        hero_label = next(iter(cover))
    hero_value = cover.get(hero_label, "")
    band_label = next((k for k in cover if "有效" in k and k.endswith("带")), "有效成本带")
    band_value = cover.get(band_label, "")

    stat_labels = [k for k in ("月采购敞口", "标的与期初价") if k in cover]
    used = {hero_label, band_label, *stat_labels, "方案日期", "出品方", "数据口径"}
    for k in cover:
        if k not in used:
            stat_labels.append(k)
            used.add(k)
    meta_pairs = [
        ("方案日期", cover.get("方案日期", _escape(report_date))),
        ("出品方", cover.get("出品方", "DerivReport · 风险管理报告模块")),
        ("数据口径", cover.get("数据口径", "合成数据演练" if simulated else "模型测算与情景推演")),
        ("任务编号", _escape(doc.task_id)),
    ]
    stats_html = "".join(
        f'<div class="stat"><span>{_escape(k)}</span><b>{cover[k]}</b></div>' for k in stat_labels
    )
    meta_html = "".join(
        f"<div><span>{_escape(k)}</span><b>{v}</b></div>" for k, v in meta_pairs
    )
    cover_note = (
        "本报告基于风险案例与衍生品测算数据自动生成，全部金额、数量、合约与价格路径均为模拟假设，"
        "结论止于方案评估，不构成任何投资或交易建议，不得据以作出真实决策。"
        if simulated
        else "本报告基于风险案例与衍生品测算数据自动生成，结论止于方案评估，"
        "不构成任何投资或交易建议，不得据以作出真实决策。"
    )
    sim_pill = (
        '<span class="sim">合成数据演练 · 不用于交易或记账</span>'
        if simulated
        else '<span class="sim">精炼版 · 仅供内部风险管理决策使用</span>'
    )
    scope_label = "合成数据演练" if simulated else "模型测算"
    stat_grid_cls = "stat-grid" if len(stat_labels) != 1 else "stat-grid single"

    # ---------- 目录：只列实际存在的章节/小节；网页预览不显示页码
    chapter_titles: dict[str, str] = {}
    chapter_numbers: dict[str, str] = {}
    present_sections: set[str] = set()
    chapter_seq = 0
    for block in doc.blocks:
        if block.type == "chapter":
            cid = block.chapter_id or ""
            if cid not in chapter_titles:
                chapter_seq += 1
                chapter_titles[cid] = block.segments[0].v if block.segments else (
                    index["titles"].get(cid, "")
                )
                seq_num = index["seq"].get(cid)
                chapter_numbers[cid] = (
                    f"{int(seq_num):02d}" if isinstance(seq_num, int) else f"{chapter_seq:02d}"
                )
        elif block.section_id:
            present_sections.add(block.section_id)

    toc_items: list[str] = []
    for ch in index["spec"]:
        cid = ch.chapter_id
        if cid not in chapter_titles:
            continue
        subs: list[str] = []
        for sec in ch.sections:
            tail = sec.key.split(".")[-1]
            sec_id = f"{cid}.{tail}"
            if sec_id not in present_sections:
                continue
            sec_title = index["section_titles"].get(sec_id, sec.title)
            subs.append(
                f'<a href="#sec-{cid}-{tail}">{_escape(sec.key)} {_escape(sec_title)}</a>'
            )
        toc_items.append(
            f'<div class="toc-item"><div class="toc-no">{chapter_numbers[cid]}</div>'
            f'<div class="toc-body"><a class="ch" href="#ch-{cid}">{_escape(chapter_titles[cid])}</a>'
            f'<div class="toc-subs">{"".join(subs)}</div></div></div>'
        )

    # ---------- 正文
    total_chapters = len(chapter_titles)
    body: list[str] = []
    current_section: str | None = None
    current_sub: str | None = None
    chapter_open = False
    for block in doc.blocks:
        if block.type == "chapter":
            if chapter_open:
                body.append("</section>")
            chapter_open = True
            cid = block.chapter_id or ""
            current_section = None
            current_sub = None
            title = chapter_titles.get(cid, "")
            body.append(
                f'<section class="chapter" id="ch-{cid}" data-block-id="{_esc_attr(block.block_id)}" '
                f'data-block-type="chapter" data-chapter="{_esc_attr(cid)}">'
                f'<div class="chap-head"><div><div class="chap-kicker">第 {int(chapter_numbers.get(cid, "01"))} 章'
                f' / 共 {total_chapters} 章</div><h2>{_escape(title)}</h2></div>'
                f'<div class="chap-no">{chapter_numbers.get(cid, "01")}</div></div>'
            )
            continue

        if block.type == "paragraph":
            if block.section_id and block.section_id != current_section:
                current_section = block.section_id
                current_sub = None
                label = section_label_for(block.section_id, edition)
                title = index["section_titles"].get(block.section_id, "")
                tail = block.section_id.split(".")[-1]
                cid = block.section_id.split(".")[0]
                body.append(
                    f'<div class="sec-head" id="sec-{cid}-{tail}">{_escape(label)}　{_escape(title)}</div>'
                )
            if block.sub_id and block.sub_id != current_sub:
                current_sub = block.sub_id
                label = sub_label_for(block.sub_id, edition)
                title = index["sub_titles"].get(block.sub_id, "")
                body.append(f'<div class="sub-head">{_escape(label)}　{_escape(title)}</div>')
            attrs = (
                f'data-block-id="{_esc_attr(block.block_id)}" data-block-type="paragraph" '
                f'data-chapter="{_esc_attr(block.chapter_id or "")}"'
            )
            content = _seg_html(block.segments, data, labels)
            if block.role == "lead":
                body.append(f'<div class="guide" id="{_esc_attr(block.block_id)}" {attrs}>{content}</div>')
            elif block.role == "quote":
                body.append(
                    f'<div class="legal-note" id="{_esc_attr(block.block_id)}" {attrs}>'
                    f'<span class="lab">免责声明</span><p>{content}</p></div>'
                )
            else:
                body.append(f'<p id="{_esc_attr(block.block_id)}" {attrs}>{content}</p>')
            continue

        if block.type == "table":
            no = labels.get(block.block_id) or block.number or ""
            kpi = getattr(block, "table_id", "") == "lite_tab_s01_kpi"
            align_map = {"left": "ta-l", "right": "ta-r", "center": "ta-c"}
            heads: list[str] = []
            for col in block.columns:
                cls = align_map.get(col.align, "ta-l")
                heads.append(f'<th class="{cls}">{_escape(col.label)}</th>')
            trs: list[str] = []
            for row in block.rows:
                tds: list[str] = []
                for ci, col in enumerate(block.columns):
                    segs = row.cells.get(col.key) or []
                    cell = _seg_html(segs, data, labels) or "—"
                    plain = "".join((s.v or "") for s in segs if s.t == "text")
                    cls = align_map.get(col.align, "ta-l")
                    if kpi and ci == 1:
                        cls += " kpi-val"
                    if len(plain) <= 16:
                        cls += " nowrap"
                    tds.append(f'<td class="{cls}">{cell}</td>')
                trs.append("<tr>" + "".join(tds) + "</tr>")
            body.append(
                f'<div id="{_esc_attr(block.block_id)}" data-block-id="{_esc_attr(block.block_id)}" '
                f'data-block-type="table" data-chapter="{_esc_attr(block.chapter_id or "")}">'
                f'<div class="block-cap"><span class="sq"></span><span class="no">{_escape(no)}</span>'
                f'<span class="ttl">{_escape(block.caption or "")}</span></div>'
                f'<div class="tbl-wrap"><table class="{"kpi" if kpi else ""}">'
                f'<thead><tr>{"".join(heads)}</tr></thead><tbody>{"".join(trs)}</tbody></table></div></div>'
            )
            continue

        if block.type == "figure":
            from .lite import LITE_FIGURES

            entry = LITE_FIGURES.get(block.chapter_id or "")
            svg = entry[0](view) if entry else ""
            if not svg:
                continue
            no = labels.get(block.block_id) or block.number or ""
            body.append(
                f'<div class="figure-card" id="{_esc_attr(block.block_id)}" '
                f'data-block-id="{_esc_attr(block.block_id)}" data-block-type="figure" '
                f'data-chapter="{_esc_attr(block.chapter_id or "")}">'
                f'<div class="block-cap"><span class="sq"></span><span class="no">{_escape(no)}</span>'
                f'<span class="ttl">{_escape(block.figure_caption or "")}</span></div>'
                f'<div class="fig-box"><img src="{svg}" alt="{_esc_attr(block.figure_caption or "")}"></div></div>'
            )
            continue

        if block.type == "section":
            # 兼容 section 作为独立块的情况
            continue

    if chapter_open:
        body.append("</section>")

    footer_note = (
        "合成数据演练 · 不用于交易或记账" if simulated else "精炼版 · 智能生成与排版"
    )
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_escape(company)} · 衍生品风险管理方案报告（精炼版）</title>
<style>{_CSS}</style>
</head>
<body>
<a id="top"></a>
<div class="sheet">
  <header class="cover">
    <div class="cover-top">
      <span class="brand">DERIVREPORT · 风险管理报告</span>
      <span class="tag">衍生品风险管理方案报告 · 精炼版</span>
    </div>
    <div class="cover-rule"></div>
    <div class="cover-main">
      <div class="eyebrow">企业商品价格风险管理方案</div>
      <h1>{_escape(short_name)}<br>{_escape(theme)}</h1>
      <p class="subtitle">{_escape(company)} · 估值日 {_escape(report_date)}</p>
      <div class="hero-card">
        <div class="hero-top"><span>方案要素卡</span><span>{_escape(scope_label)}</span></div>
        <div class="hero-label">{_escape(hero_label or "主推结构")}</div>
        <div class="hero-val">{hero_value or "—"}</div>
        <div class="hero-div"></div>
        <div class="band-row"><span class="band-label">{_escape(band_label)}</span><span class="band-val">{band_value or "—"}</span></div>
      </div>
      <div class="{stat_grid_cls}">{stats_html}</div>
      <div class="cover-meta">{meta_html}</div>
    </div>
    <div class="cover-foot">
      <div>
        <p>{_escape(cover_note)}</p>
        {sim_pill}
      </div>
      <span class="ids">{_escape(doc.task_id)} · {_escape(report_date)}</span>
    </div>
  </header>
  <main class="content">
    <nav class="toc">
      <div class="toc-head"><span class="en">CONTENTS</span><h2>目 录</h2></div>
      <div class="toc-grid">{''.join(toc_items)}</div>
    </nav>
    {''.join(body)}
    <footer class="doc-footer">
      <div>{_escape(company)} · 衍生品风险管理方案报告<br>精炼版 · 智能生成与排版</div>
      <div style="text-align:right;">DerivReport · 风险管理报告模块<br><span class="sim-pill">{footer_note}</span></div>
    </footer>
  </main>
</div>
</body>
</html>
"""


def is_lite_doc(doc: DocModel) -> bool:
    return normalize_edition(getattr(doc, "report_edition", "detailed")) == REPORT_EDITION_LITE
