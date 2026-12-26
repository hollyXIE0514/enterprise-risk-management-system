"""文档生成与校验：模板填充，数字全部来自计算内核，生成后逐项比对。"""

from __future__ import annotations

import json
import re
import sqlite3

from engine import assess_effectiveness, measure
from engine.models import money

from . import service

AMOUNT_RE = re.compile(r"(?<![\d.,])-?\d[\d,]*\.\d{2}(?![\d%])")
PERCENT_RE = re.compile(r"-?\d+(?:\.\d+)?%")


def _fmt(value) -> str:
    return f"{money(value):,.2f}"


def validate_markdown(markdown: str, allowed: set[str], required: list[str]) -> dict:
    percents = PERCENT_RE.findall(markdown)
    stripped = PERCENT_RE.sub(" ", markdown)
    amounts = AMOUNT_RE.findall(stripped)

    unknown = sorted({n for n in amounts + percents if n not in allowed})
    missing = [n for n in required if n not in markdown]
    return {
        "passed": not unknown and not missing,
        "checked": len(amounts) + len(percents),
        "unknown": unknown,
        "missing": missing,
    }


def build_memo(conn: sqlite3.Connection, relation_id: str) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)

    rel = service._load_relation(row)
    val = service._load_valuation(conn, relation_id)
    m = measure(rel, val)
    eff = assess_effectiveness(rel, val)
    period = service._period_of(val)

    numbers = {
        "instrumentFV": _fmt(m.instrument_pnl),
        "hedgedPV": _fmt(m.hedged_pnl),
        "effective": _fmt(m.deferred_oci),
        "ineffective": _fmt(m.ineffective_pnl),
        "reserve": _fmt(m.deferred_oci),
        "offset": f"{eff.offset:.2%}",
        "ratio": f"{rel.ratio:.2f}",
    }

    unit = json.loads(row["display_json"] or "{}").get("quantityUnit")
    sections = [
        {
            "title": "一、交易背景与风险管理目标",
            "paragraphs": [
                f"本关系为{rel.type.label}，被套期项目为{rel.hedged.description or '相关项目'}，"
                f"{'数量' if unit else '金额'} {rel.hedged.notional:,.0f} {unit or rel.hedged.currency}，预计到期日 {rel.hedged.maturity}。",
                f"套期工具为{rel.instrument.description or rel.instrument.kind.label}，"
                f"{'名义数量' if unit else '名义金额'} {rel.instrument.notional:,.0f} {unit or rel.instrument.currency}，"
                f"存续期 {rel.instrument.start} 至 {rel.instrument.end}。",
            ],
        },
        {
            "title": "二、被套期风险",
            "paragraphs": [f"指定套期的风险为{rel.hedged.risk.label}，该风险成分可单独识别并可靠计量。"],
        },
        {
            "title": "三、有效性评估",
            "paragraphs": [
                f"本期抵销比率 {numbers['offset']}，套期比率 {numbers['ratio']}，"
                f"工具变动 {numbers['instrumentFV']}，被套期项目变动 {numbers['hedgedPV']}。",
                f"有效部分 {numbers['effective']} 计入其他综合收益，"
                f"无效部分 {numbers['ineffective']} 计入当期损益。",
            ],
        },
        {
            "title": "四、期末计量与结论",
            "paragraphs": [
                f"截至 {val.as_of}，储备余额 {numbers['reserve']}，"
                f"结论为{eff.conclusion.label}。",
            ],
        },
    ]

    memory = service.relation_memory(conn, relation_id)
    history = [f"{e['at'][:10]} {e['actor']} {e['action']}" for e in memory["events"][:3]]
    sections.append({
        "title": "五、历史判断",
        "paragraphs": history or ["暂无历史操作记录。"],
    })

    markdown = [f"# 套期关系指定备忘录（{row['id']}）", ""]
    for section in sections:
        markdown.append(f"## {section['title']}")
        markdown.append("")
        for paragraph in section["paragraphs"]:
            markdown.append(paragraph)
            markdown.append("")
    text = "\n".join(markdown).strip() + "\n"

    allowed = set(numbers.values()) | {
        f"{rel.hedged.notional:,.0f}", f"{rel.instrument.notional:,.0f}", period, str(val.as_of),
    }
    required = [numbers["instrumentFV"], numbers["hedgedPV"], numbers["effective"],
                numbers["ineffective"], numbers["offset"]]
    validation = validate_markdown(text, allowed, required)
    if not validation["passed"]:
        raise ValueError(
            "文档数值校验未通过：未知金额 " + "、".join(validation["unknown"])
            + "；缺失 " + "、".join(validation["missing"])
        )

    return {
        "relationId": row["id"],
        "period": period,
        "markdown": text,
        "json": {"relationId": row["id"], "period": period, "sections": sections, "numbers": numbers},
        "validation": validation,
    }




def _docx_paragraph(text: str, *, bold: bool = False, size: int = 22,
                    center: bool = False, before: int = 0, after: int = 120) -> str:
    from xml.sax.saxutils import escape

    props = [f'<w:spacing w:before="{before}" w:after="{after}" w:line="360" w:lineRule="auto"/>']
    if center:
        props.append('<w:jc w:val="center"/>')
    run_props = ['<w:rFonts w:ascii="宋体" w:eastAsia="宋体" w:hAnsi="宋体"/>',
                 f'<w:sz w:val="{size}"/>']
    if bold:
        run_props.append("<w:b/>")
    return (
        "<w:p><w:pPr>" + "".join(props) + "</w:pPr>"
        "<w:r><w:rPr>" + "".join(run_props) + "</w:rPr>"
        f'<w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'
    )


def build_memo_docx(conn: sqlite3.Connection, relation_id: str) -> bytes:
    """用标准库生成 Word，不依赖 python-docx 或 pandoc。"""
    from io import BytesIO
    from zipfile import ZIP_DEFLATED, ZipFile

    memo = build_memo(conn, relation_id)
    body = [
        _docx_paragraph(f"套期关系指定备忘录（{relation_id}）", bold=True, size=32, center=True, after=200),
        _docx_paragraph(f"报告期：{memo['period']}", size=20, center=True, after=240),
    ]
    for section in memo["json"]["sections"]:
        body.append(_docx_paragraph(section["title"], bold=True, size=26, before=160, after=100))
        for paragraph in section["paragraphs"]:
            body.append(_docx_paragraph(paragraph))
    body.append(_docx_paragraph("本文档由套期会计智能体生成，金额与比率已通过内核校验。", size=20, before=200))

    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>" + "".join(body) +
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/></w:sectPr>'
        "</w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/></Relationships>'
    )

    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", document)
    return buffer.getvalue()


def memo_batch(conn: sqlite3.Connection, relation_ids: list[str] | None = None) -> dict:
    """批量生成指定备忘录；单条失败不影响其他关系。"""
    if relation_ids is None:
        relation_ids = [r["id"] for r in conn.execute("SELECT id FROM hedge_relation ORDER BY id").fetchall()]
    items = []
    for relation_id in relation_ids:
        try:
            memo = build_memo(conn, relation_id)
            items.append({
                "relationId": relation_id, "period": memo["period"], "ok": True,
                "validation": memo["validation"], "markdown": memo["markdown"],
            })
        except Exception as exc:
            items.append({"relationId": relation_id, "ok": False, "error": str(exc)})
    return {"items": items,
            "summary": {"total": len(items), "ok": sum(1 for i in items if i["ok"]),
                        "failed": sum(1 for i in items if not i["ok"])}}


def memo_batch_zip(conn: sqlite3.Connection, relation_ids: list[str] | None = None) -> bytes:
    """打包多条关系的 Markdown、Word 和清单。"""
    from io import BytesIO
    from zipfile import ZIP_DEFLATED, ZipFile

    batch = memo_batch(conn, relation_ids)
    out = BytesIO()
    manifest = []
    with ZipFile(out, "w", ZIP_DEFLATED) as zf:
        for item in batch["items"]:
            relation_id = item["relationId"]
            if not item["ok"]:
                manifest.append({"relationId": relation_id, "ok": False, "error": item["error"]})
                continue
            zf.writestr(f"{relation_id}.md", item["markdown"])
            zf.writestr(f"{relation_id}.docx", build_memo_docx(conn, relation_id))
            manifest.append({
                "relationId": relation_id, "period": item["period"], "ok": True,
                "validation": item["validation"],
            })
        zf.writestr("manifest.json", __import__("json").dumps(
            {"generatedAt": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
             "summary": batch["summary"], "items": manifest}, ensure_ascii=False, indent=2))
    return out.getvalue()
