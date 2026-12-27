"""审计包恢复报告导出。"""

from __future__ import annotations

import io
import sqlite3
from datetime import datetime


def _data(conn: sqlite3.Connection, archive_id: str, user: dict) -> tuple[dict, dict, list]:
    from . import service
    archive = service.get_audit_archive(conn, archive_id)
    preview = service.restore_audit_package(conn, archive["package"], user, apply=False)
    records = [r for r in service.audit_restore_records(conn) if r.get("archiveId") == archive_id]
    return archive, preview, records


def xlsx(conn: sqlite3.Connection, archive_id: str, user: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    archive, preview, records = _data(conn, archive_id, user)
    wb = Workbook()
    ws = wb.active
    ws.title = "封面"
    ws["A1"] = "审计包恢复报告"
    ws["A1"].font = Font(size=18, bold=True)
    ws["A3"] = "归档编号"
    ws["B3"] = archive_id
    ws["A4"] = "包哈希"
    ws["B4"] = archive.get("packageHash") or archive.get("package", {}).get("packageHash", "")
    ws["A5"] = "期间"
    ws["B5"] = archive.get("package", {}).get("period", "")
    ws["A6"] = "生成时间"
    ws["B6"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 80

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

    sheet("恢复记录", ["记录编号", "时间", "操作人", "关系", "测试", "凭证", "分录行", "储备", "附件", "审批"],
          [[r.get("id"), r.get("createdAt"), r.get("createdBy"), r.get("relations"), r.get("tests"),
            r.get("entries"), r.get("journalLines"), r.get("reserveRows"), r.get("attachments"),
            r.get("approvals")] for r in records],
          [18, 22, 12, 10, 10, 10, 10, 10, 10, 10])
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

    archive, preview, records = _data(conn, archive_id, user)
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(10.5)
    style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")
    title = doc.add_heading("审计包恢复报告", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f"归档编号：{archive_id}")
    doc.add_paragraph(f"期间：{archive.get('package', {}).get('period', '')}")
    doc.add_paragraph(f"恢复次数：{len(records)}")
    doc.add_heading("一、恢复记录", level=1)
    table = doc.add_table(rows=1, cols=5); table.style = "Table Grid"
    for idx, text in enumerate(["记录", "时间", "操作人", "关系", "测试"]):
        table.rows[0].cells[idx].text = text
    for r in records:
        cells = table.add_row().cells
        cells[0].text = str(r.get("id", "")); cells[1].text = str(r.get("createdAt", ""))
        cells[2].text = str(r.get("createdBy", "")); cells[3].text = str(r.get("relations", 0))
        cells[4].text = str(r.get("tests", 0))
    doc.add_heading("二、恢复预览", level=1)
    table = doc.add_table(rows=1, cols=4); table.style = "Table Grid"
    for idx, text in enumerate(["关系", "动作", "主体", "差异数量"]):
        table.rows[0].cells[idx].text = text
    for x in preview.get("items", []):
        cells = table.add_row().cells
        cells[0].text = str(x.get("relationId", "")); cells[1].text = str(x.get("action", ""))
        cells[2].text = str(x.get("entity", "")); cells[3].text = str(len(x.get("differences") or []))
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
