"""情景压力预警处理报表导出。"""

from __future__ import annotations

import io
import sqlite3
from datetime import datetime


def _data(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    from . import service
    return service.group_scenario_analysis(conn, {"code": "stress"}, user)


def _status(value: str | None) -> str:
    return {"ack": "已确认", "ignored": "已忽略"}.get(value or "open", "待处理")


def xlsx(conn: sqlite3.Connection, user: dict | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    data = _data(conn, user)
    wb = Workbook()
    ws = wb.active
    ws.title = "封面"
    ws["A1"] = "情景压力预警处理报表"
    ws["A1"].font = Font(size=18, bold=True)
    ws["A3"] = "期间"
    ws["B3"] = data.get("period", "")
    ws["A4"] = "情景"
    ws["B4"] = (data.get("scenario") or {}).get("label", "")
    ws["A5"] = "生成时间"
    ws["B5"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 32
    headers = ["预警码", "标题", "指标", "变动值", "阈值", "处理状态", "处理说明", "处理人", "处理时间"]
    sh = wb.create_sheet("预警清单")
    for idx, header in enumerate(headers, start=1):
        cell = sh.cell(row=1, column=idx, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2563EB")
    for r_idx, alert in enumerate(data.get("alerts", []), start=2):
        values = [alert.get("code"), alert.get("title"), alert.get("metric"), alert.get("value"),
                  alert.get("threshold"), _status(alert.get("status")), alert.get("note"),
                  alert.get("actedBy"), alert.get("actedAt")]
        for c_idx, value in enumerate(values, start=1):
            sh.cell(row=r_idx, column=c_idx, value=value)
    for idx, width in enumerate([18, 32, 12, 14, 14, 12, 30, 12, 22], start=1):
        sh.column_dimensions[chr(64 + idx)].width = width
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
    title = doc.add_heading("情景压力预警处理报表", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f"期间：{data.get('period', '')}")
    doc.add_paragraph(f"情景：{(data.get('scenario') or {}).get('label', '')}")
    table = doc.add_table(rows=1, cols=5); table.style = "Table Grid"
    for idx, text in enumerate(["预警码", "标题", "变动值", "处理状态", "处理说明"]):
        table.rows[0].cells[idx].text = text
    for alert in data.get("alerts", []):
        cells = table.add_row().cells
        cells[0].text = str(alert.get("code", "")); cells[1].text = str(alert.get("title", ""))
        cells[2].text = str(alert.get("value", "")); cells[3].text = _status(alert.get("status"))
        cells[4].text = str(alert.get("note", ""))
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
