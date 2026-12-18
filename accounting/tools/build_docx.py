#!/usr/bin/env python3
"""Build a print-ready DOCX from the PRD markdown.

pandoc handles structure (headings, lists, tables, inline bold); this script
takes over typography: A4 page, Chinese fonts, 1.5 line spacing, table borders,
header shading and page numbers.

Usage:
    python build_docx.py input.md output.docx [--preview]
"""

import re
import subprocess
import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

BODY_FONT = "宋体"
HEAD_FONT = "黑体"
KAI_FONT = "楷体"
LATIN_FONT = "Times New Roman"

PREVIEW_FONTS = {
    "宋体": "Songti SC",
    "黑体": "Heiti SC",
    "楷体": "Kaiti SC",
}

TEXT_WIDTH_CM = 21.0 - 3.18 * 2  # A4 minus left/right margins
TWIPS_PER_CM = 1440 / 2.54


def set_run_fonts(run, eastasia, size=None, bold=None, color=None, latin=LATIN_FONT):
    run.font.name = latin
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        rfonts.attrib.pop(qn(attr), None)
    rfonts.set(qn("w:ascii"), latin)
    rfonts.set(qn("w:hAnsi"), latin)
    rfonts.set(qn("w:cs"), latin)
    rfonts.set(qn("w:eastAsia"), eastasia)
    rfonts.set(qn("w:hint"), "eastAsia")
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)


def set_style_fonts(style, eastasia, size=None, bold=None, color=None):
    style.font.name = LATIN_FONT
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        rfonts.attrib.pop(qn(attr), None)
    rfonts.set(qn("w:ascii"), LATIN_FONT)
    rfonts.set(qn("w:hAnsi"), LATIN_FONT)
    rfonts.set(qn("w:cs"), LATIN_FONT)
    rfonts.set(qn("w:eastAsia"), eastasia)
    rfonts.set(qn("w:hint"), "eastAsia")
    if size is not None:
        style.font.size = Pt(size)
    if bold is not None:
        style.font.bold = bold
    if color is not None:
        style.font.color.rgb = RGBColor.from_string(color)



def set_document_language(doc, eastasia="zh-CN"):
    styles_el = doc.styles.element
    defaults = styles_el.find(qn("w:docDefaults"))
    if defaults is None:
        return
    rpr_default = defaults.find(qn("w:rPrDefault"))
    if rpr_default is None:
        return
    rpr = rpr_default.find(qn("w:rPr"))
    if rpr is None:
        return
    lang = rpr.find(qn("w:lang"))
    if lang is None:
        lang = OxmlElement("w:lang")
        rpr.append(lang)
    lang.set(qn("w:val"), "en-US")
    lang.set(qn("w:eastAsia"), eastasia)


def setup_page(doc):
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.54)
    section.bottom_margin = Cm(2.54)
    section.left_margin = Cm(3.18)
    section.right_margin = Cm(3.18)
    section.header_distance = Cm(1.5)
    section.footer_distance = Cm(1.5)


def setup_styles(doc, fonts):
    styles = doc.styles

    normal = styles["Normal"]
    set_style_fonts(normal, fonts[BODY_FONT], size=12, color="000000")
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(0)

    for name in ("Body Text", "First Paragraph"):
        st = styles[name]
        set_style_fonts(st, fonts[BODY_FONT], size=12, color="000000")
        pf = st.paragraph_format
        pf.first_line_indent = Pt(24)
        pf.line_spacing = 1.5
        pf.space_before = Pt(0)
        pf.space_after = Pt(6)
        pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    compact = styles["Compact"]
    set_style_fonts(compact, fonts[BODY_FONT], size=12, color="000000")
    compact.paragraph_format.line_spacing = 1.5
    compact.paragraph_format.space_before = Pt(0)
    compact.paragraph_format.space_after = Pt(3)

    block = styles["Block Text"]
    set_style_fonts(block, fonts[KAI_FONT], size=10.5, color="595959")
    block.paragraph_format.line_spacing = 1.5
    block.paragraph_format.space_before = Pt(6)
    block.paragraph_format.space_after = Pt(12)
    block.paragraph_format.left_indent = Cm(0.74)
    block.paragraph_format.right_indent = Cm(0.74)

    specs = {
        "Heading 1": (24, False, 0, 24),
        "Heading 2": (16, False, 18, 8),
        "Heading 3": (14, False, 12, 6),
        "Heading 4": (12, True, 9, 4),
    }
    for name, (size, bold, before, after) in specs.items():
        st = styles[name]
        set_style_fonts(st, fonts[HEAD_FONT], size=size, bold=bold, color="000000")
        pf = st.paragraph_format
        pf.space_before = Pt(before)
        pf.space_after = Pt(after)
        pf.line_spacing = 1.3
        pf.keep_with_next = True
        pf.first_line_indent = Pt(0)


def shade_cell(cell, hex_fill):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcpr.append(shd)


def set_cell_width(cell, twips):
    tcpr = cell._tc.get_or_add_tcPr()
    tcw = tcpr.find(qn("w:tcW"))
    if tcw is None:
        tcw = OxmlElement("w:tcW")
        tcpr.append(tcw)
    tcw.set(qn("w:w"), str(int(twips)))
    tcw.set(qn("w:type"), "dxa")


def add_borders(table):
    tblpr = table._tbl.tblPr
    drop_children(tblpr, "w:tblBorders")
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "808080")
        borders.append(el)
    tblpr.append(borders)


def set_cell_margins(table):
    tblpr = table._tbl.tblPr
    drop_children(tblpr, "w:tblCellMar")
    mar = OxmlElement("w:tblCellMar")
    for edge, width in (("top", 40), ("left", 80), ("bottom", 40), ("right", 80)):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:w"), str(width))
        el.set(qn("w:type"), "dxa")
        mar.append(el)
    tblpr.append(mar)


TBLPR_ORDER = [
    "tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize",
    "tblStyleColBandSize", "tblW", "jc", "tblCellSpacing", "tblInd",
    "tblBorders", "shd", "tblLayout", "tblCellMar", "tblLook", "tblCaption",
    "tblDescription",
]
TRPR_ORDER = [
    "cnfStyle", "divId", "gridBefore", "gridAfter", "wBefore", "wAfter",
    "cantSplit", "trHeight", "tblHeader", "tblCellSpacing", "jc", "hidden",
    "ins", "del", "trPrChange",
]
TCPR_ORDER = [
    "cnfStyle", "tcW", "gridSpan", "hMerge", "vMerge", "tcBorders", "shd",
    "noWrap", "tcMar", "textDirection", "tcFitText", "vAlign", "hideMark",
    "headers", "cellIns", "cellDel", "cellMerge", "tcPrChange",
]


def drop_children(parent, tag):
    for el in parent.findall(qn(tag)):
        parent.remove(el)


def reorder_children(parent, order):
    rank = {name: i for i, name in enumerate(order)}
    kids = list(parent)
    kids.sort(key=lambda el: rank.get(el.tag.split("}")[-1], len(order)))
    for el in kids:
        parent.remove(el)
    for el in kids:
        parent.append(el)


def normalize_table_order(table):
    reorder_children(table._tbl.tblPr, TBLPR_ORDER)
    for tr in table._tbl.tr_lst:
        trpr = tr.find(qn("w:trPr"))
        if trpr is not None:
            reorder_children(trpr, TRPR_ORDER)
        for tc in tr.tc_lst:
            tcpr = tc.find(qn("w:tcPr"))
            if tcpr is not None:
                reorder_children(tcpr, TCPR_ORDER)


def display_width(text):
    return sum(2 if ord(ch) > 127 else 1 for ch in text)


def column_widths(table, total_twips):
    cols = len(table.columns)
    maxlen = [4] * cols
    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            if idx >= cols:
                break
            maxlen[idx] = max(maxlen[idx], display_width(cell.text.strip()))

    weights = [min(m, 46) ** 0.62 for m in maxlen]
    total = sum(weights)
    widths = [total_twips * w / total for w in weights]

    min_w = 1.5 * TWIPS_PER_CM
    for _ in range(4):
        deficit = sum(min_w - w for w in widths if w < min_w)
        if deficit <= 0:
            break
        donor = sum(w for w in widths if w > min_w)
        widths = [
            min_w if w < min_w else w - deficit * (w / donor)
            for w in widths
        ]
    return widths


def format_table(table, fonts, header_bold=True):
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    tblpr = table._tbl.tblPr

    tblw = tblpr.find(qn("w:tblW"))
    if tblw is None:
        tblw = OxmlElement("w:tblW")
        tblpr.append(tblw)
    tblw.set(qn("w:type"), "pct")
    tblw.set(qn("w:w"), "5000")

    drop_children(tblpr, "w:tblLayout")
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tblpr.append(layout)

    add_borders(table)
    set_cell_margins(table)

    widths = column_widths(table, TEXT_WIDTH_CM * TWIPS_PER_CM)
    for idx, grid_col in enumerate(table._tbl.tblGrid.gridCol_lst):
        grid_col.set(qn("w:w"), str(int(widths[idx])))

    for r_idx, row in enumerate(table.rows):
        trpr = row._tr.get_or_add_trPr()
        if trpr.find(qn("w:cantSplit")) is None:
            cant = OxmlElement("w:cantSplit")
            trpr.append(cant)
        if r_idx == 0 and trpr.find(qn("w:tblHeader")) is None:
            header = OxmlElement("w:tblHeader")
            trpr.append(header)

        for c_idx, cell in enumerate(row.cells):
            if c_idx >= len(widths):
                break
            set_cell_width(cell, widths[c_idx])
            tcpr = cell._tc.get_or_add_tcPr()
            valign = tcpr.find(qn("w:vAlign"))
            if valign is None:
                valign = OxmlElement("w:vAlign")
                tcpr.append(valign)
            valign.set(qn("w:val"), "center")
            if r_idx == 0:
                shade_cell(cell, "EDEDED")

            for para in cell.paragraphs:
                pf = para.paragraph_format
                pf.first_line_indent = Pt(0)
                pf.left_indent = Pt(0)
                pf.space_before = Pt(1)
                pf.space_after = Pt(1)
                pf.line_spacing = 1.15
                for run in para.runs:
                    set_run_fonts(
                        run,
                        fonts[BODY_FONT],
                        size=10.5,
                        bold=(header_bold and r_idx == 0) or None,
                        color="000000",
                    )

    normalize_table_order(table)


def add_page_number_footer(doc, fonts):
    footer = doc.sections[0].footer
    para = footer.paragraphs[0]
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    para.paragraph_format.first_line_indent = Pt(0)
    para.paragraph_format.space_before = Pt(0)
    para.paragraph_format.space_after = Pt(0)

    def text_run(text):
        run = para.add_run(text)
        set_run_fonts(run, fonts[BODY_FONT], size=9, color="7F7F7F")
        return run

    def field(instr):
        run = para.add_run()
        set_run_fonts(run, fonts[BODY_FONT], size=9, color="7F7F7F")
        begin = OxmlElement("w:fldChar")
        begin.set(qn("w:fldCharType"), "begin")
        instr_el = OxmlElement("w:instrText")
        instr_el.set(qn("xml:space"), "preserve")
        instr_el.text = instr
        sep = OxmlElement("w:fldChar")
        sep.set(qn("w:fldCharType"), "separate")
        placeholder = OxmlElement("w:t")
        placeholder.text = "1"
        end = OxmlElement("w:fldChar")
        end.set(qn("w:fldCharType"), "end")
        for el in (begin, instr_el, sep, placeholder, end):
            run._r.append(el)

    text_run("第 ")
    field(" PAGE ")
    text_run(" 页  共 ")
    field(" NUMPAGES ")
    text_run(" 页")


def style_headings(doc):
    for para in doc.paragraphs:
        if para.style.name.startswith("Heading"):
            for run in para.runs:
                run.font.bold = run.font.bold if run.font.bold is not None else False

    # Document title: the single Heading 1 at the top
    first = doc.paragraphs[0]
    if first.style.name == "Heading 1":
        first.alignment = WD_ALIGN_PARAGRAPH.CENTER
        first.paragraph_format.space_before = Pt(36)
        first.paragraph_format.space_after = Pt(24)
        for run in first.runs:
            run.font.size = Pt(24)


def style_journal_entries(doc):
    for para in doc.paragraphs:
        text = para.text.strip()
        if text.startswith("借：") or text.startswith("贷："):
            pf = para.paragraph_format
            pf.first_line_indent = Pt(0)
            pf.left_indent = Cm(1.2)
            pf.space_after = Pt(3)



def style_hyperlinks(doc, fonts, size=12):
    from docx.text.run import Run

    body = doc.element.body
    for hyperlink in body.iter(qn("w:hyperlink")):
        for r in hyperlink.iter(qn("w:r")):
            set_run_fonts(Run(r, None), fonts[BODY_FONT], size=size)


def page_break_before_section_one(doc):
    for para in doc.paragraphs:
        if para.style.name == "Heading 2" and para.text.strip().startswith("1 文档说明"):
            para.paragraph_format.page_break_before = True
            break


def main():
    argv = sys.argv[1:]
    flags = {a.split("=", 1)[0]: a.split("=", 1)[1] for a in argv if a.startswith("--") and "=" in a}
    positional = [a for a in argv if not a.startswith("--")]
    src, dst = positional[0], positional[1]
    preview = "--preview" in argv
    title = flags.get("--title", "套期保值会计智能体产品需求文档")
    subject = flags.get("--subject", "套期保值会计智能体 PRD")
    author = flags.get("--author", "产品组")
    comments = flags.get("--comments", "V1.0 评审稿")
    fonts = PREVIEW_FONTS if preview else {k: k for k in PREVIEW_FONTS}

    tmp = Path(dst).with_suffix(".tmp.docx")
    subprocess.run(["pandoc", src, "-o", str(tmp)], check=True)

    doc = Document(str(tmp))
    setup_page(doc)
    set_document_language(doc)
    setup_styles(doc, fonts)
    style_headings(doc)
    style_journal_entries(doc)
    style_hyperlinks(doc, fonts)
    page_break_before_section_one(doc)

    for table in doc.tables:
        format_table(table, fonts)

    add_page_number_footer(doc, fonts)

    props = doc.core_properties
    props.title = title
    props.subject = subject
    props.author = author
    props.comments = comments

    doc.save(dst)
    tmp.unlink(missing_ok=True)
    print(f"saved {dst}")


if __name__ == "__main__":
    main()
