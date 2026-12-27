"""合并报表导出：Excel 和 Word。"""

from __future__ import annotations

import io
import sqlite3
from datetime import datetime


def _data(conn: sqlite3.Connection) -> dict:
    from . import service
    return service.bootstrap(conn)


def _money(value) -> str:
    try:
        return f"¥ {float(value):,.2f}"
    except Exception:
        return str(value or "")


def xlsx(conn: sqlite3.Connection) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    data = _data(conn)
    meta = data.get("meta") or {}
    cons = data.get("consolidation") or {}
    exposure = data.get("consolidatedExposure") or {}
    translation = data.get("translationDifferences") or {}
    reconciliation = data.get("translationReconciliation") or {}
    costs = data.get("hedgeCosts") or {}

    wb = Workbook()
    cover = wb.active
    cover.title = "封面"
    cover["A1"] = "套期会计合并报表"
    cover["A1"].font = Font(size=20, bold=True)
    cover["A3"] = "集团报告主体"
    cover["B3"] = meta.get("entity", "")
    cover["A4"] = "报告期"
    cover["B4"] = meta.get("period", "")
    cover["A5"] = "集团报告货币"
    cover["B5"] = cons.get("groupCurrency", "CNY")
    cover["A6"] = "生成时间"
    cover["B6"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cover.column_dimensions["A"].width = 20
    cover.column_dimensions["B"].width = 60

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

    sheet("主体汇总", ["主体", "功能货币", "汇率", "关系", "生效", "本币储备", "折算储备", "无效部分", "敞口笔数", "折算敞口"],
          [[e.get("name"), e.get("currency"), e.get("fxRate"), e.get("relations"), e.get("active"),
            e.get("localReserve"), e.get("reserve"), e.get("ineffective"), e.get("exposureCount"), e.get("exposureAmount")]
           for e in cons.get("entities", [])],
          [28, 10, 10, 8, 8, 16, 16, 16, 10, 16])
    sheet("合并抵销", ["转出主体", "转入主体", "类型", "原币金额", "币种", "折算金额", "依据", "说明", "登记人"],
          [[e.get("fromEntityId"), e.get("toEntityId"), e.get("effect"), e.get("amount"), e.get("currency"),
            e.get("groupAmount"), e.get("reference"), e.get("note"), e.get("createdBy")]
           for e in cons.get("eliminations", [])],
          [14, 14, 10, 16, 8, 16, 28, 34, 12])
    detail_rows = []
    for detail in cons.get("entityDetails", []):
        for e in detail.get("eliminations", []):
            detail_rows.append([detail.get("entityName"), "转入" if e.get("direction") == "inbound" else "转出",
                                e.get("fromEntityId"), e.get("toEntityId"), e.get("effect"),
                                e.get("groupAmount"), e.get("reference")])
    sheet("主体抵销明细", ["主体", "方向", "转出", "转入", "类型", "折算金额", "依据"],
          detail_rows, [24, 8, 14, 14, 10, 16, 28])
    sheet("集团净敞口", ["到期月", "币种", "汇率", "折算收入", "折算支出", "抵销影响", "折算净额"],
          [[r.get("bucket"), r.get("currency"), r.get("fxRate"), r.get("inflow"), r.get("outflow"),
            r.get("eliminated"), r.get("net")] for r in exposure.get("rows", [])],
          [12, 10, 10, 16, 16, 16, 16])
    recon_map = {r.get("relationId"): r for r in reconciliation.get("rows", [])}
    sheet("外币折算", ["关系", "主体", "币种", "期初汇率", "期末汇率", "折算差额", "套期储备", "勾稽状态"],
          [[r.get("relationId"), r.get("entity"), r.get("currency"), r.get("inceptionRate"),
            r.get("currentRate"), r.get("translationDifference"), r.get("hedgeReserve"),
            recon_map.get(r.get("relationId"), {}).get("status", "")] for r in translation.get("rows", [])],
          [18, 24, 10, 12, 12, 16, 16, 12])
    sheet("套期成本", ["关系", "币种", "工具变动", "即期要素", "套期成本", "折算成本", "来源"],
          [[r.get("relationId"), r.get("currency"), r.get("instrumentFV"), r.get("spotComponent"),
            r.get("costOfHedging"), r.get("costOfHedgingCny"), r.get("source")]
           for r in costs.get("rows", []) if "error" not in r],
          [18, 10, 16, 16, 16, 16, 22])

    for sh_name, cols in (("主体汇总", (6, 7, 8, 10)), ("合并抵销", (4, 6)), ("主体抵销明细", (6,)),
                          ("集团净敞口", (4, 5, 6, 7)), ("外币折算", (4, 5, 6, 7)), ("套期成本", (3, 4, 5, 6))):
        ws = wb[sh_name]
        for col in cols:
            for row in range(2, ws.max_row + 1):
                ws.cell(row=row, column=col).number_format = '#,##0.00'
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def docx(conn: sqlite3.Connection) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt

    data = _data(conn)
    meta = data.get("meta") or {}
    cons = data.get("consolidation") or {}
    exposure = data.get("consolidatedExposure") or {}
    translation = data.get("translationDifferences") or {}
    costs = data.get("hedgeCosts") or {}

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(10.5)
    style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")

    title = doc.add_heading("套期会计合并报表", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f"集团报告主体：{meta.get('entity', '')}")
    doc.add_paragraph(f"报告期：{meta.get('period', '')}　　报告货币：{cons.get('groupCurrency', 'CNY')}")
    doc.add_paragraph(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    def table(title, headers, rows):
        doc.add_heading(title, level=1)
        table_obj = doc.add_table(rows=1, cols=len(headers))
        table_obj.style = "Table Grid"
        for idx, text in enumerate(headers):
            table_obj.rows[0].cells[idx].text = text
        for row in rows:
            cells = table_obj.add_row().cells
            for idx, value in enumerate(row):
                cells[idx].text = str(value if value is not None else "")

    table("一、主体汇总", ["主体", "币种", "折算储备", "无效部分", "折算敞口"],
          [[e.get("name"), e.get("currency"), _money(e.get("reserve")), _money(e.get("ineffective")),
            _money(e.get("exposureAmount"))] for e in cons.get("entities", [])])
    table("二、合并抵销", ["转出", "转入", "类型", "原币", "折算", "依据"],
          [[e.get("fromEntityId"), e.get("toEntityId"), e.get("effect"), _money(e.get("amount")),
            _money(e.get("groupAmount")), e.get("reference")] for e in cons.get("eliminations", [])])
    table("三、集团净敞口", ["到期月", "币种", "汇率", "折算净额"],
          [[r.get("bucket"), r.get("currency"), r.get("fxRate"), _money(r.get("net"))] for r in exposure.get("rows", [])])
    table("四、外币报表折算差额", ["关系", "币种", "期初", "期末", "折算差额"],
          [[r.get("relationId"), r.get("currency"), r.get("inceptionRate"), r.get("currentRate"),
            _money(r.get("translationDifference"))] for r in translation.get("rows", [])])
    table("五、套期成本", ["关系", "币种", "套期成本", "折算成本"],
          [[r.get("relationId"), r.get("currency"), _money(r.get("costOfHedging")),
            _money(r.get("costOfHedgingCny"))] for r in costs.get("rows", []) if "error" not in r])
    doc.add_paragraph("本报告由系统根据主体汇总、合并抵销、净敞口、外币折算和套期成本数据自动生成。")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
