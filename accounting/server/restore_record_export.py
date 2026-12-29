"""恢复记录导出。"""

from __future__ import annotations

import io
import sqlite3
from datetime import datetime


def _data(conn: sqlite3.Connection, filters: dict | None = None) -> list[dict]:
    from . import service
    filters = filters or {}
    return service.audit_restore_records(
        conn, archive_id=filters.get("archiveId"), period=filters.get("period"),
        created_by=filters.get("createdBy"), date_from=filters.get("dateFrom"),
        date_to=filters.get("dateTo"),
    )


def xlsx(conn: sqlite3.Connection, filters: dict | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    rows = _data(conn, filters)
    wb = Workbook()
    ws = wb.active
    ws.title = "恢复记录"
    headers = ["记录编号", "归档编号", "期间", "操作人", "时间", "关系", "测试", "凭证", "分录行",
               "储备", "附件", "审批", "包哈希"]
    for idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=idx, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2563EB")
    for r_idx, record in enumerate(rows, start=2):
        values = [record.get("id"), record.get("archiveId"), record.get("period"), record.get("createdBy"),
                  record.get("createdAt"), record.get("relations"), record.get("tests"), record.get("entries"),
                  record.get("journalLines"), record.get("reserveRows"), record.get("attachments"),
                  record.get("approvals"), record.get("packageHash")]
        for c_idx, value in enumerate(values, start=1):
            ws.cell(row=r_idx, column=c_idx, value=value)
    for idx, width in enumerate([18, 20, 12, 12, 22, 8, 8, 8, 8, 8, 8, 8, 40], start=1):
        ws.column_dimensions[chr(64 + idx)].width = width
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def docx(conn: sqlite3.Connection, filters: dict | None = None) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt

    records = _data(conn, filters)
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(10.5)
    style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")
    title = doc.add_heading("审计包恢复记录", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    table = doc.add_table(rows=1, cols=7); table.style = "Table Grid"
    for idx, text in enumerate(["记录", "归档", "时间", "操作人", "关系", "测试", "凭证"]):
        table.rows[0].cells[idx].text = text
    for r in records:
        cells = table.add_row().cells
        cells[0].text = str(r.get("id", "")); cells[1].text = str(r.get("archiveId", ""))
        cells[2].text = str(r.get("createdAt", "")); cells[3].text = str(r.get("createdBy", ""))
        cells[4].text = str(r.get("relations", 0)); cells[5].text = str(r.get("tests", 0))
        cells[6].text = str(r.get("entries", 0))
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
