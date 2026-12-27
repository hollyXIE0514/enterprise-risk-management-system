"""披露报告导出：Excel 工作簿和 Word 文档。"""

from __future__ import annotations

import io
import sqlite3
from datetime import datetime


def _data(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    from . import service

    # JSON 审计包、Word 和 Excel 必须使用同一期间关系、披露和主体范围。
    return service.period_export_dataset(conn, user)


def _money(value) -> str:
    try:
        return f"¥ {float(value):,.2f}"
    except Exception:
        return str(value or "")


def xlsx(conn: sqlite3.Connection, user: dict | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    data = _data(conn, user)
    meta = data.get("meta") or {}
    disclosure = data.get("disclosure") or []
    relations = data.get("relations") or []
    consolidation = data.get("consolidation") or {}

    wb = Workbook()
    ws = wb.active
    ws.title = "封面"
    ws["A1"] = "套期会计披露报告"
    ws["A1"].font = Font(size=20, bold=True)
    ws["A3"] = "会计主体"
    ws["B3"] = meta.get("entity", "")
    ws["A4"] = "报告期"
    ws["B4"] = meta.get("period", "")
    ws["A5"] = "报告日"
    ws["B5"] = meta.get("asOf", "")
    ws["A6"] = "生成时间"
    ws["B6"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ws["A8"] = "说明"
    ws["B8"] = "本报告由系统根据关系档案、估值、储备台账和总账数据自动生成；金额单位为人民币元。"
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 80

    def sheet(title, headers, rows, widths):
        sh = wb.create_sheet(title)
        for idx, header in enumerate(headers, start=1):
            cell = sh.cell(row=1, column=idx, value=header)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="2563EB")
            cell.alignment = Alignment(horizontal="center", vertical="center")
        for r_idx, row in enumerate(rows, start=2):
            for c_idx, value in enumerate(row, start=1):
                sh.cell(row=r_idx, column=c_idx, value=value)
        for idx, width in enumerate(widths, start=1):
            sh.column_dimensions[get_column_letter(idx)].width = width
        sh.freeze_panes = "A2"
        return sh

    sheet("披露数据",
          ["披露项", "准则", "类型", "金额 / 说明", "数据来源", "勾稽状态"],
          [[d.get("item"), d.get("standard"), d.get("type"), d.get("value"), d.get("source"),
            "已勾稽" if d.get("check") == "ok" else "待复核"] for d in disclosure],
          [36, 16, 10, 28, 24, 12])

    sheet("套期关系",
          ["关系编号", "名称", "类型", "状态", "工具变动", "项目变动", "储备", "无效部分", "抵销比率"],
          [[r.get("id"), r.get("name"), r.get("typeLabel"), r.get("status"),
            r.get("valuation", {}).get("instrumentFV"), r.get("valuation", {}).get("hedgedPV"),
            r.get("valuation", {}).get("reserve"), r.get("valuation", {}).get("ineffective"),
            r.get("valuation", {}).get("offset")] for r in relations],
          [20, 34, 18, 12, 16, 16, 16, 16, 12])

    reserve_rows = []
    for r in relations:
        roll = r.get("reserveRoll")
        if roll:
            reserve_rows.append([r.get("id"), r.get("name"), roll.get("period"), roll.get("opening"),
                                 roll.get("additions"), roll.get("reclassified"), roll.get("closing")])
    sheet("储备滚动", ["关系编号", "名称", "期间", "期初", "本期增加", "本期结转", "期末"],
          reserve_rows, [20, 34, 12, 16, 16, 16, 16])

    entity_rows = [[e.get("name"), e.get("relations"), e.get("active"), e.get("reserve"),
                    e.get("ineffective"), e.get("exposureCount"), e.get("exposureAmount")]
                   for e in consolidation.get("entities", [])]
    sheet("主体汇总", ["主体", "关系数", "生效数", "储备", "无效部分", "敞口笔数", "敞口金额"],
          entity_rows, [34, 12, 12, 16, 16, 14, 16])

    # 金额列格式
    for sh, cols in (("套期关系", (5, 6, 7, 8)), ("储备滚动", (4, 5, 6, 7)), ("主体汇总", (4, 5, 7))):
        ws2 = wb[sh]
        for col in cols:
            for row in range(2, ws2.max_row + 1):
                ws2.cell(row=row, column=col).number_format = '#,##0.00'
    for row in range(2, wb["披露数据"].max_row + 1):
        cell = wb["披露数据"].cell(row=row, column=4)
        if isinstance(cell.value, (int, float)):
            cell.number_format = '#,##0.00'

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def docx(conn: sqlite3.Connection, user: dict | None = None) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt

    data = _data(conn, user)
    meta = data.get("meta") or {}
    disclosure = data.get("disclosure") or []
    relations = data.get("relations") or []

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(10.5)
    style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")

    title = doc.add_heading("套期会计披露报告", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f"会计主体：{meta.get('entity', '')}")
    doc.add_paragraph(f"报告期：{meta.get('period', '')}　　报告日：{meta.get('asOf', '')}")
    doc.add_paragraph(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    doc.add_paragraph("本报告由系统根据关系档案、估值、储备台账和总账数据自动生成；金额单位为人民币元。")

    doc.add_heading("一、披露数据", level=1)
    table = doc.add_table(rows=1, cols=5)
    table.style = "Table Grid"
    for idx, text in enumerate(["披露项", "类型", "金额 / 说明", "数据来源", "勾稽状态"]):
        table.rows[0].cells[idx].text = text
    for d in disclosure:
        cells = table.add_row().cells
        cells[0].text = str(d.get("item", ""))
        cells[1].text = "文字" if d.get("type") == "text" else "金额"
        cells[2].text = str(d.get("value", "")) if d.get("type") == "text" else _money(d.get("value"))
        cells[3].text = str(d.get("source", ""))
        cells[4].text = "已勾稽" if d.get("check") == "ok" else "待复核"

    doc.add_heading("二、套期关系汇总", level=1)
    table = doc.add_table(rows=1, cols=6)
    table.style = "Table Grid"
    for idx, text in enumerate(["关系", "类型", "状态", "工具变动", "储备", "无效部分"]):
        table.rows[0].cells[idx].text = text
    for r in relations:
        v = r.get("valuation", {})
        cells = table.add_row().cells
        cells[0].text = f"{r.get('id', '')} {r.get('name', '')}"
        cells[1].text = str(r.get("typeLabel", ""))
        cells[2].text = str(r.get("status", ""))
        cells[3].text = _money(v.get("instrumentFV"))
        cells[4].text = _money(v.get("reserve"))
        cells[5].text = _money(v.get("ineffective"))

    doc.add_heading("三、储备滚动", level=1)
    reserve_rows = [r for r in relations if r.get("reserveRoll")]
    if reserve_rows:
        table = doc.add_table(rows=1, cols=6)
        table.style = "Table Grid"
        for idx, text in enumerate(["关系", "期间", "期初", "本期增加", "本期结转", "期末"]):
            table.rows[0].cells[idx].text = text
        for r in reserve_rows:
            roll = r["reserveRoll"]
            cells = table.add_row().cells
            cells[0].text = str(r.get("id", ""))
            cells[1].text = str(roll.get("period", ""))
            cells[2].text = _money(roll.get("opening"))
            cells[3].text = _money(roll.get("additions"))
            cells[4].text = _money(roll.get("reclassified"))
            cells[5].text = _money(roll.get("closing"))
    else:
        doc.add_paragraph("本期无储备滚动数据。")

    doc.add_heading("四、编制说明", level=1)
    doc.add_paragraph("1. 本报告仅列示系统内已记录且可追溯的套期关系、估值、储备与披露数据。")
    doc.add_paragraph("2. 披露金额由关系档案、估值快照和储备台账自动汇总；文字披露项以客户最终披露文本为准。")
    doc.add_paragraph("3. 报告中的会计判断、有效性结论和储备结转仍需人工复核。")

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
