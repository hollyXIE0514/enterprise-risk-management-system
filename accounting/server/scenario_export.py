"""情景分析结果导出（关系级与集团级）。"""

from __future__ import annotations

import io
import sqlite3
from datetime import datetime


def _headers(sh, headers):
    from openpyxl.styles import Font, PatternFill

    for idx, header in enumerate(headers, start=1):
        cell = sh.cell(row=1, column=idx, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2563EB")
    sh.freeze_panes = "A2"


def xlsx(conn: sqlite3.Connection, payload: dict, user: dict | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    from . import service
    data = service.scenario_analysis(conn, payload, user)
    wb = Workbook()
    ws = wb.active
    ws.title = "封面"
    ws["A1"] = "套期会计情景分析结果"
    ws["A1"].font = Font(size=18, bold=True)
    ws["A3"] = "情景"
    ws["B3"] = data["scenario"].get("label", "")
    ws["A4"] = "说明"
    ws["B4"] = data["scenario"].get("description", "")
    ws["A5"] = "估值日"
    ws["B5"] = data.get("asOf", "")
    ws["A6"] = "生成时间"
    ws["B6"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 70

    sh = wb.create_sheet("汇总")
    _headers(sh, ["项目", "基准", "情景", "变动"])
    rows = [
        ("储备", data["base"]["reserve"], data["summary"]["reserve"], data["summary"]["reserveDelta"]),
        ("无效部分", data["base"]["ineffective"], data["summary"]["ineffective"], data["summary"]["ineffectiveDelta"]),
    ]
    for r_idx, row in enumerate(rows, start=2):
        for c_idx, value in enumerate(row, start=1):
            sh.cell(row=r_idx, column=c_idx, value=value)
    for idx, width in enumerate([20, 18, 18, 18], start=1):
        sh.column_dimensions[chr(64 + idx)].width = width

    sh = wb.create_sheet("按关系")
    _headers(sh, ["关系", "名称", "基准储备", "情景储备", "储备变动", "基准无效", "情景无效", "情景结论"])
    for r_idx, item in enumerate(data.get("rows", []), start=2):
        values = [item.get("relationId"), item.get("name"), item.get("baseReserve"), item.get("scenarioReserve"),
                  item.get("reserveDelta"), item.get("baseIneffective"), item.get("scenarioIneffective"),
                  item.get("scenarioConclusion") or item.get("error", "")]
        for c_idx, value in enumerate(values, start=1):
            sh.cell(row=r_idx, column=c_idx, value=value)
    for idx, width in enumerate([16, 30, 14, 14, 14, 14, 14, 14], start=1):
        sh.column_dimensions[chr(64 + idx)].width = width
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def docx(conn: sqlite3.Connection, payload: dict, user: dict | None = None) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt

    from . import service
    data = service.scenario_analysis(conn, payload, user)
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(10.5)
    style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")
    title = doc.add_heading("套期会计情景分析结果", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f"情景：{data['scenario'].get('label', '')}；{data['scenario'].get('description', '')}")
    doc.add_paragraph(f"估值日：{data.get('asOf', '')}")
    doc.add_heading("一、汇总", level=1)
    table = doc.add_table(rows=1, cols=4); table.style = "Table Grid"
    for idx, text in enumerate(["项目", "基准", "情景", "变动"]):
        table.rows[0].cells[idx].text = text
    for label, base, scenario, delta in [
        ("储备", data["base"]["reserve"], data["summary"]["reserve"], data["summary"]["reserveDelta"]),
        ("无效部分", data["base"]["ineffective"], data["summary"]["ineffective"], data["summary"]["ineffectiveDelta"]),
    ]:
        cells = table.add_row().cells
        cells[0].text = label; cells[1].text = str(base); cells[2].text = str(scenario); cells[3].text = str(delta)
    doc.add_heading("二、按关系", level=1)
    table = doc.add_table(rows=1, cols=5); table.style = "Table Grid"
    for idx, text in enumerate(["关系", "名称", "基准储备", "情景储备", "情景结论"]):
        table.rows[0].cells[idx].text = text
    for item in data.get("rows", []):
        cells = table.add_row().cells
        cells[0].text = str(item.get("relationId", "")); cells[1].text = str(item.get("name", ""))
        cells[2].text = str(item.get("baseReserve", "")); cells[3].text = str(item.get("scenarioReserve", ""))
        cells[4].text = str(item.get("scenarioConclusion") or item.get("error", ""))
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def group_xlsx(conn: sqlite3.Connection, payload: dict, user: dict | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    from . import service
    data = service.group_scenario_analysis(conn, payload, user)
    wb = Workbook()
    ws = wb.active
    ws.title = "封面"
    ws["A1"] = "集团情景压力测试"
    ws["A1"].font = Font(size=18, bold=True)
    ws["A3"] = "情景"
    ws["B3"] = data["scenario"].get("label", "")
    ws["A4"] = "说明"
    ws["B4"] = data["scenario"].get("description", "")
    ws["A5"] = "期间"
    ws["B5"] = data.get("period", "")
    ws["A6"] = "生成时间"
    ws["B6"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 70

    sh = wb.create_sheet("集团汇总")
    _headers(sh, ["项目", "基准", "情景", "变动"])
    for r_idx, row in enumerate([
        ("合并净储备", data["base"]["netReserve"], data["scenarioTotals"]["netReserve"], data["delta"]["netReserve"]),
        ("集团净敞口", data["base"]["exposure"], data["scenarioTotals"]["exposure"], data["delta"]["exposure"]),
        ("外币折算差额", data["base"]["translation"], data["scenarioTotals"]["translation"], data["delta"]["translation"]),
    ], start=2):
        for c_idx, value in enumerate(row, start=1):
            sh.cell(row=r_idx, column=c_idx, value=value)
    for idx, width in enumerate([20, 18, 18, 18], start=1):
        sh.column_dimensions[chr(64 + idx)].width = width

    sh = wb.create_sheet("按主体")
    _headers(sh, ["主体", "币种", "基准储备", "情景储备", "储备变动", "情景无效部分"])
    for r_idx, item in enumerate(data.get("entities", []), start=2):
        values = [item.get("name"), item.get("currency"), item.get("baseReserve"), item.get("scenarioReserve"),
                  item.get("reserveDelta"), item.get("scenarioIneffective")]
        for c_idx, value in enumerate(values, start=1):
            sh.cell(row=r_idx, column=c_idx, value=value)
    for idx, width in enumerate([28, 10, 16, 16, 16, 18], start=1):
        sh.column_dimensions[chr(64 + idx)].width = width

    sh = wb.create_sheet("预警")
    _headers(sh, ["预警", "说明", "阈值", "处理状态", "处理说明", "处理人", "处理时间"])
    for r_idx, item in enumerate(data.get("alerts", []), start=2):
        status = {"ack": "已确认", "ignored": "已忽略"}.get(item.get("status"), "待处理")
        values = [item.get("title"), item.get("detail"), item.get("threshold"), status,
                  item.get("note"), item.get("actedBy"), item.get("actedAt")]
        for c_idx, value in enumerate(values, start=1):
            sh.cell(row=r_idx, column=c_idx, value=value)
    for idx, width in enumerate([32, 48, 14, 14, 28, 12, 22], start=1):
        sh.column_dimensions[chr(64 + idx)].width = width
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def group_docx(conn: sqlite3.Connection, payload: dict, user: dict | None = None) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt

    from . import service
    data = service.group_scenario_analysis(conn, payload, user)
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(10.5)
    style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")
    title = doc.add_heading("集团情景压力测试", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f"情景：{data['scenario'].get('label', '')}；{data['scenario'].get('description', '')}")
    doc.add_paragraph(f"期间：{data.get('period', '')}")
    doc.add_heading("一、集团汇总", level=1)
    table = doc.add_table(rows=1, cols=4); table.style = "Table Grid"
    for idx, text in enumerate(["项目", "基准", "情景", "变动"]):
        table.rows[0].cells[idx].text = text
    for row in [
        ("合并净储备", data["base"]["netReserve"], data["scenarioTotals"]["netReserve"], data["delta"]["netReserve"]),
        ("集团净敞口", data["base"]["exposure"], data["scenarioTotals"]["exposure"], data["delta"]["exposure"]),
        ("外币折算差额", data["base"]["translation"], data["scenarioTotals"]["translation"], data["delta"]["translation"]),
    ]:
        cells = table.add_row().cells
        for idx, value in enumerate(row):
            cells[idx].text = str(value)
    doc.add_heading("二、按主体", level=1)
    table = doc.add_table(rows=1, cols=5); table.style = "Table Grid"
    for idx, text in enumerate(["主体", "币种", "基准储备", "情景储备", "储备变动"]):
        table.rows[0].cells[idx].text = text
    for item in data.get("entities", []):
        cells = table.add_row().cells
        cells[0].text = str(item.get("name", "")); cells[1].text = str(item.get("currency", ""))
        cells[2].text = str(item.get("baseReserve", "")); cells[3].text = str(item.get("scenarioReserve", ""))
        cells[4].text = str(item.get("reserveDelta", ""))
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
