# -*- coding: utf-8 -*-
"""报告 PDF 导出（v35 负责人需求）：已渲染的报告文本 → PDF 字节流。

确定性导出：不调用 LLM、不重算任何分数——输入就是 render_report 的产出
文本（report_analyst），排版只做"文本 → 标题/段落/表格"的结构映射，解析
规则与前端 prettifyReport 对齐：

- 报告头（= 分隔线之间两行）→ 标题块 + 元信息行
- 【一、敞口判断】式节头 → 节标题（accent 下划线）
- ### 子标题 / **加粗行** → 子标题
- "- " 起行 → 项目符号段
- "|" 起行的连续段 → markdown 表格（第二行 |---| 分隔行丢弃）→ reportlab Table
- 【当前保障评估】式建议子标题 → accent 子标题（不匹配节头编号模式）
- ⚠ 开头 → 警示样式

中文字体用 reportlab 内置 CID 字体 STSong-Light（无需携带字体文件，阅读器
端渲染）；每次导出独立 ByteIO，返回完整 PDF 字节流。
"""
from __future__ import annotations

import io
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import (HRFlowable, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

# CID 字体注册（进程级一次；重复注册无害）
_FONT = "STSong-Light"
if _FONT not in pdfmetrics.getRegisteredFontNames():
    pdfmetrics.registerFont(UnicodeCIDFont(_FONT))

_BRAND = colors.HexColor("#0B1B2B")      # ink
_ACCENT = colors.HexColor("#0E7490")     # cyan-700
_GREY = colors.HexColor("#64748B")
_BODY = colors.HexColor("#1E293B")
_WARN = colors.HexColor("#B45309")

_S_TITLE = ParagraphStyle("t", fontName=_FONT, fontSize=15, leading=21,
                          textColor=_BRAND, spaceAfter=3)
_S_META = ParagraphStyle("m", fontName=_FONT, fontSize=8.5, leading=13,
                         textColor=_GREY, spaceAfter=2)
_S_HEAD = ParagraphStyle("h", fontName=_FONT, fontSize=12.5, leading=17,
                         textColor=_BRAND, spaceBefore=12, spaceAfter=4)
_S_SUB = ParagraphStyle("s", fontName=_FONT, fontSize=10.5, leading=15,
                        textColor=_ACCENT, spaceBefore=8, spaceAfter=3)
_S_BODY = ParagraphStyle("b", fontName=_FONT, fontSize=10, leading=15,
                         textColor=_BODY, spaceAfter=2)
_S_BULL = ParagraphStyle("u", fontName=_FONT, fontSize=10, leading=15,
                         textColor=_BODY, leftIndent=14, spaceAfter=1.5)
_S_WARN = ParagraphStyle("w", fontName=_FONT, fontSize=9.5, leading=14,
                         textColor=_WARN, spaceBefore=4)

# 节头：【一、敞口判断】+ 可选（后缀）；建议子标题【当前保障评估】无编号
_RE_SEC = re.compile(r"^【([一二三四五六七八九十]+、[^】]+)】(?:（([^）]*)）)?\s*$")
_RE_SUBPL = re.compile(r"^【([^】]+)】\s*$")

_TBL_STYLE = TableStyle([
    ("FONTNAME", (0, 0), (-1, -1), _FONT),
    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
    ("BACKGROUND", (0, 0), (-1, 0), _ACCENT),
    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")]),
    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ("TOPPADDING", (0, 0), (-1, -1), 3),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ("LEFTPADDING", (0, 0), (-1, -1), 5),
    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
])


def _md(text: str) -> str:
    """行内 markdown → Paragraph 迷你 HTML（先转义再回填 <b>）。"""
    t = escape(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    return t


def _footer(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont(_FONT, 7.5)
    canvas.setFillColor(_GREY)
    canvas.drawString(18 * mm, 12 * mm,
                      "RiskCase 套保风险分析报告 · 分数与分流均为确定性代码产出，LLM 仅解释")
    canvas.drawRightString(A4[0] - 18 * mm, 12 * mm, f"第 {doc.page} 页")
    canvas.restoreState()


def render_pdf(report_text: str) -> bytes:
    """报告文本 → PDF 字节流（确定性排版，零 LLM、零重算）。"""
    story: list = []
    lines = (report_text or "").splitlines()
    sep_seen = 0
    tbl_rows: list[list[str]] = []

    def flush_table() -> None:
        nonlocal tbl_rows
        if not tbl_rows:
            return
        data = [[c.strip() for c in r] for r in tbl_rows]
        if len(data) >= 2 and all(re.fullmatch(r"[-: ]*", c) for c in data[1]):
            data.pop(1)   # markdown 分隔行
        width = A4[0] - 36 * mm
        ncol = max(len(r) for r in data)
        col_w = [width / ncol] * ncol
        story.append(Spacer(1, 3))
        story.append(Table(data, colWidths=col_w, style=_TBL_STYLE, hAlign="LEFT"))
        story.append(Spacer(1, 4))
        tbl_rows = []

    for raw in lines:
        line = raw.rstrip()
        if line.startswith("|"):
            cells = [c for c in line.strip().strip("|").split("|")]
            tbl_rows.append(cells)
            continue
        flush_table()

        if line.startswith("="):
            sep_seen += 1
            continue
        if not line.strip():
            story.append(Spacer(1, 3))
            continue
        if line.startswith("-" * 8):   # 细分隔线
            story.append(Spacer(1, 2))
            story.append(HRFlowable(width="100%", thickness=0.5,
                                    color=colors.HexColor("#E2E8F0")))
            continue

        m = _RE_SEC.match(line.strip())
        if m:
            suffix = f"（{m.group(2)}）" if m.group(2) else ""
            story.append(Paragraph(f"{_md(m.group(1))}{_md(suffix)}", _S_HEAD))
            story.append(HRFlowable(width="100%", thickness=1.2, color=_ACCENT,
                                    spaceAfter=5))
            continue
        m = _RE_SUBPL.match(line.strip())
        if m and not line.strip().startswith("【 RiskCase"):
            story.append(Paragraph(_md(m.group(1)), _S_SUB))
            continue
        if line.startswith("### "):
            story.append(Paragraph(_md(line[4:].strip()), _S_SUB))
            continue
        if line.strip().startswith("**") and line.strip().endswith("**") \
                and line.strip().count("**") == 2:
            story.append(Paragraph(_md(line.strip().strip("*")), _S_SUB))
            continue
        if line.startswith("- "):
            story.append(Paragraph("• " + _md(line[2:].strip()), _S_BULL))
            continue
        if line.startswith("⚠") or line.startswith("（推断）"):
            story.append(Paragraph(_md(line.strip()), _S_WARN))
            continue

        # 报告头两行：首个内容行=标题，次行=元信息
        if sep_seen < 2 and not story:
            story.append(Paragraph(_md(line.strip()), _S_TITLE))
            continue
        if sep_seen < 2 and len(story) == 1:
            story.append(Paragraph(_md(line.strip()), _S_META))
            story.append(HRFlowable(width="100%", thickness=1.2, color=_BRAND,
                                    spaceBefore=3, spaceAfter=6))
            continue
        story.append(Paragraph(_md(line.strip()), _S_BODY))
    flush_table()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4,
                            leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=18 * mm,
                            title="RiskCase 套保风险分析报告")
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()
