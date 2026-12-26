"""审计包恢复前差异报告导出。"""

from __future__ import annotations

import io
import sqlite3
from datetime import datetime


def _preview(conn: sqlite3.Connection, archive_id: str, user: dict) -> tuple[dict, dict]:
    from . import service
    archive = service.get_audit_archive(conn, archive_id)
    result = service.restore_audit_package(conn, archive["package"], user, apply=False)
    return archive, result


def xlsx(conn: sqlite3.Connection, archive_id: str, user: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    archive, preview = _preview(conn, archive_id, user)
    wb = Workbook()
    cover = wb.active
    cover.title = "封面"
    cover["A1"] = "审计包恢复前差异报告"
    cover["A1"].font = Font(size=20, bold=True)
    cover["A3"] = "归档编号"
    cover["B3"] = archive_id
    cover["A4"] = "包类型"
    cover["B4"] = archive.get("package", {}).get("scope", "")
    cover["A5"] = "期间"
    cover["B5"] = archive.get("package", {}).get("period", "")
    cover["A6"] = "生成时间"
    cover["B6"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cover["A8"] = "摘要"
    cover["B8"] = "；".join(f"{k} {v}" for k, v in preview.get("summary", {}).items())
    cover.column_dimensions["A"].width = 18
    cover.column_dimensions["B"].width = 80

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

    sheet("恢复预览", ["关系", "动作", "主体", "差异数量"],
          [[x.get("relationId"), x.get("action"), x.get("entity"), len(x.get("differences") or [])]
           for x in preview.get("items", [])], [20, 12, 28, 12])
    diff_rows = []
    for x in preview.get("items", []):
        for d in x.get("differences") or []:
            diff_rows.append([x.get("relationId"), d.get("field"), d.get("current"), d.get("package")])
    sheet("差异明细", ["关系", "字段", "当前值", "审计包值"], diff_rows, [20, 30, 40, 40])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def docx(conn: sqlite3.Connection, archive_id: str, user: dict) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt

    archive, preview = _preview(conn, archive_id, user)
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(10.5)
    style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")
    title = doc.add_heading("审计包恢复前差异报告", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f"归档编号：{archive_id}")
    doc.add_paragraph(f"期间：{archive.get('package', {}).get('period', '')}")
    doc.add_paragraph("摘要：" + "；".join(f"{k} {v}" for k, v in preview.get("summary", {}).items()))
    doc.add_heading("一、恢复预览", level=1)
    table = doc.add_table(rows=1, cols=4); table.style = "Table Grid"
    for idx, text in enumerate(["关系", "动作", "主体", "差异数量"]):
        table.rows[0].cells[idx].text = text
    for x in preview.get("items", []):
        cells = table.add_row().cells
        cells[0].text = str(x.get("relationId", "")); cells[1].text = str(x.get("action", ""))
        cells[2].text = str(x.get("entity", "")); cells[3].text = str(len(x.get("differences") or []))
    doc.add_heading("二、差异明细", level=1)
    table = doc.add_table(rows=1, cols=4); table.style = "Table Grid"
    for idx, text in enumerate(["关系", "字段", "当前值", "审计包值"]):
        table.rows[0].cells[idx].text = text
    for x in preview.get("items", []):
        for d in x.get("differences") or []:
            cells = table.add_row().cells
            cells[0].text = str(x.get("relationId", "")); cells[1].text = str(d.get("field", ""))
            cells[2].text = str(d.get("current", "")); cells[3].text = str(d.get("package", ""))
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
