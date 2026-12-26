"""合并报表版本差异导出。"""

from __future__ import annotations

import io
import sqlite3
from datetime import datetime


def _data(conn: sqlite3.Connection, left_id: str, right_id: str) -> dict:
    from . import service
    return service.compare_consolidation_reports(conn, left_id, right_id)


def xlsx(conn: sqlite3.Connection, left_id: str, right_id: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    data = _data(conn, left_id, right_id)
    wb = Workbook()
    ws = wb.active
    ws.title = "封面"
    ws["A1"] = "合并报表版本差异"
    ws["A1"].font = Font(size=18, bold=True)
    ws["A3"] = "基准版本"
    ws["B3"] = f"v{data['left'].get('version')}"
    ws["A4"] = "对比版本"
    ws["B4"] = f"v{data['right'].get('version')}"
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

    sheet("指标对比", ["指标", "基准", "对比", "变动"],
          [[m.get("label"), m.get("left"), m.get("right"), m.get("delta")] for m in data.get("metrics", [])],
          [28, 18, 18, 18])
    sheet("主体对比", ["主体", "基准储备", "对比储备", "储备变动", "基准无效", "对比无效"],
          [[e.get("name"), e.get("reserveLeft"), e.get("reserveRight"), e.get("reserveDelta"),
            e.get("ineffectiveLeft"), e.get("ineffectiveRight")] for e in data.get("entities", [])],
          [28, 16, 16, 16, 16, 16])
    elim = data.get("eliminations") or {}
    sheet("新增抵销", ["编号", "转出", "转入", "类型", "折算金额", "依据"],
          [[e.get("id"), e.get("fromEntityId"), e.get("toEntityId"), e.get("effect"),
            e.get("groupAmount"), e.get("reference")] for e in elim.get("added", [])],
          [18, 14, 14, 10, 16, 28])
    sheet("删除抵销", ["编号", "转出", "转入", "类型", "折算金额", "依据"],
          [[e.get("id"), e.get("fromEntityId"), e.get("toEntityId"), e.get("effect"),
            e.get("groupAmount"), e.get("reference")] for e in elim.get("removed", [])],
          [18, 14, 14, 10, 16, 28])
    sheet("变更抵销", ["编号", "基准依据", "对比依据", "基准金额", "对比金额"],
          [[c.get("id"), (c.get("left") or {}).get("reference"), (c.get("right") or {}).get("reference"),
            (c.get("left") or {}).get("groupAmount"), (c.get("right") or {}).get("groupAmount")]
           for c in elim.get("changed", [])],
          [18, 28, 28, 16, 16])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def docx(conn: sqlite3.Connection, left_id: str, right_id: str) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt

    data = _data(conn, left_id, right_id)
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(10.5)
    style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")
    title = doc.add_heading("合并报表版本差异", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f"基准向量：v{data['left'].get('version')}　对比版本：v{data['right'].get('version')}")
    for heading, headers, rows in (
        ("一、指标对比", ["指标", "基准", "对比", "变动"],
         [[m.get("label"), m.get("left"), m.get("right"), m.get("delta")] for m in data.get("metrics", [])]),
        ("二、主体对比", ["主体", "基准储备", "对比储备", "变动"],
         [[e.get("name"), e.get("reserveLeft"), e.get("reserveRight"), e.get("reserveDelta")]
          for e in data.get("entities", [])]),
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
