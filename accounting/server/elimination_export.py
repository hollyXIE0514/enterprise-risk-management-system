"""多币种合并抵销明细导出。"""

from __future__ import annotations

import io
import sqlite3
from datetime import datetime


def _data(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    from . import service
    return service.consolidation(conn, user)


def xlsx(conn: sqlite3.Connection, user: dict | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    data = _data(conn, user)
    wb = Workbook()
    ws = wb.active
    ws.title = "封面"
    ws["A1"] = "多币种合并抵销明细"
    ws["A1"].font = Font(size=18, bold=True)
    ws["A3"] = "期间"
    ws["B3"] = data.get("period", "")
    ws["A4"] = "集团报告货币"
    ws["B4"] = data.get("groupCurrency", "CNY")
    ws["A5"] = "生成时间"
    ws["B5"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 40

    def sheet(title, headers, rows, widths):
        sh = wb.create_sheet(title)
        for idx, header in enumerate(headers, start=1):
            cell = sh.cell(row=1, column=idx, value=header)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="2563EB")
        for r_idx, row in enumerate(rows, start=2):
            for c_idx, value in enumerate(row, start=1):
                sh.cell(row=r_idx, column=c_idx, value=value)
        for idx, width in enumerate(widths, start=1):
            sh.column_dimensions[chr(64 + idx)].width = width
        sh.freeze_panes = "A2"

    sheet("合并抵销", ["转出主体", "转入主体", "类型", "原币金额", "币种", "折算金额", "依据", "说明", "登记人"],
          [[e.get("fromEntityId"), e.get("toEntityId"), e.get("effect"), e.get("amount"), e.get("currency"),
            e.get("groupAmount"), e.get("reference"), e.get("note"), e.get("createdBy")]
           for e in data.get("eliminations", [])],
          [14, 14, 10, 16, 10, 16, 28, 34, 12])
    detail_rows = []
    exposure_rows = []
    for detail in data.get("entityDetails", []):
        for e in detail.get("eliminations", []):
            detail_rows.append([detail.get("entityName"), "转入" if e.get("direction") == "inbound" else "转出",
                                e.get("fromEntityId"), e.get("toEntityId"), e.get("effect"),
                                e.get("groupAmount"), e.get("reference")])
        for exp in detail.get("internalExposures", []):
            exposure_rows.append([detail.get("entityName"), exp.get("id"), exp.get("ref"),
                                  exp.get("counterpartyEntityId"), exp.get("currency"),
                                  exp.get("amount"), exp.get("groupAmount")])
    sheet("主体抵销明细", ["主体", "方向", "转出", "转入", "类型", "折算金额", "依据"], detail_rows, [26, 10, 14, 14, 10, 16, 28])
    sheet("内部敞口", ["主体", "敞口", "单据号", "对手方", "币种", "原币金额", "折算金额"], exposure_rows,
          [26, 18, 18, 14, 10, 16, 16])
    sheet("自动建议", ["内部敞口", "主体", "匹配", "金额", "说明", "依据"],
          [[x.get("sourceExposureId"), f"{x.get('fromEntityId')} → {x.get('toEntityId')}",
            "双方匹配" if x.get("paired") else ("金额不一致" if x.get("matchType") == "mismatch" else "单边"),
            x.get("amount"), x.get("note"), x.get("reference")]
           for x in data.get("suggestions", [])],
          [18, 20, 12, 16, 36, 28])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def docx(conn: sqlite3.Connection, user: dict | None = None) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt

    data = _data(conn, user)
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(10.5)
    style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")
    title = doc.add_heading("多币种合并抵销明细", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f"期间：{data.get('period', '')}　报告货币：{data.get('groupCurrency', 'CNY')}")
    for heading, headers, rows in (
        ("一、合并抵销", ["转出", "转入", "类型", "原币", "折算", "依据"],
         [[e.get("fromEntityId"), e.get("toEntityId"), e.get("effect"), e.get("amount"),
           e.get("groupAmount"), e.get("reference")] for e in data.get("eliminations", [])]),
        ("二、内部敞口", ["主体", "单据号", "对手方", "币种", "折算金额"],
         [[d.get("entityName"), x.get("ref"), x.get("counterpartyEntityId"), x.get("currency"),
           x.get("groupAmount")] for d in data.get("entityDetails", []) for x in d.get("internalExposures", [])]),
    ):
        doc.add_heading(heading, level=1)
        table = doc.add_table(rows=1, cols=len(headers)); table.style = "Table Grid"
        for idx, text in enumerate(headers):
            table.rows[0].cells[idx].text = text
        for row in rows:
            cells = table.add_row().cells
            for idx, value in enumerate(row):
                cells[idx].text = str(value if value is not None else "")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
