"""报告层：把一次计量组装成可打印的结果。"""

from __future__ import annotations

import unicodedata
from dataclasses import asdict
from decimal import Decimal

from .accounts import AccountMap
from .journal import build
from .ledger import check_entries
from .measure import measure
from .models import HedgeRelation, Valuation, money
from .rules import assess_effectiveness, check_eligibility, is_eligible


def build_report(relation: HedgeRelation, valuation: Valuation, accounts: AccountMap | None = None) -> dict:
    rules = check_eligibility(relation)
    effectiveness = assess_effectiveness(relation, valuation)
    measurement = measure(relation, valuation)
    entries = build(relation, measurement, valuation.as_of, accounts=accounts)
    checks = check_entries(entries)

    return {
        "relation": {
            "id": relation.id,
            "name": relation.name,
            "entity": relation.entity,
            "type": relation.type.value,
            "type_label": relation.type.label,
            "designated_on": relation.designated_on.isoformat(),
        },
        "rules": [asdict(r) for r in rules],
        "eligible": is_eligible(rules),
        "effectiveness": {
            "economic": effectiveness.economic,
            "credit_ok": effectiveness.credit_ok,
            "ratio_ok": effectiveness.ratio_ok,
            "offset": str(effectiveness.offset),
            "conclusion": effectiveness.conclusion.value,
            "conclusion_label": effectiveness.conclusion.label,
            "notes": list(effectiveness.notes),
        },
        "measurement": {
            "instrument_pnl": str(measurement.instrument_pnl),
            "hedged_pnl": str(measurement.hedged_pnl),
            "deferred_oci": str(measurement.deferred_oci),
            "ineffective_pnl": str(measurement.ineffective_pnl),
            "offset": str(measurement.offset),
            "carrying_adjustment": str(measurement.carrying_adjustment),
            "cost_of_hedging_oci": str(measurement.cost_of_hedging_oci),
            "total_oci": str(measurement.total_oci),
            "notes": list(measurement.notes),
        },
        "entries": [
            {
                "no": e.no,
                "date": e.entry_date.isoformat(),
                "summary": e.summary,
                "lines": [
                    {"account": line.account, "debit": str(line.debit), "credit": str(line.credit)}
                    for line in e.lines
                ],
                "debit_total": str(e.debit_total),
                "credit_total": str(e.credit_total),
                "balanced": e.balanced,
            }
            for e in entries
        ],
        "checks": {
            "balanced": checks.balanced,
            "debit_total": str(checks.debit_total),
            "credit_total": str(checks.credit_total),
            "entry_count": checks.entry_count,
        },
    }


def _fmt(value) -> str:
    return f"{money(value):,.2f}"


def _pad(text: str, width: int) -> str:
    """按显示宽度补空格，中文按两个字符算。"""
    current = sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)
    return text + " " * max(0, width - current)


def _flag(rule: dict) -> str:
    if rule["severity"] == "fail":
        return "[失败]" if not rule["passed"] else "[通过]"
    if rule["severity"] == "warn":
        return "[提示]"
    return "[通过]"


def format_report(report: dict) -> str:
    rel = report["relation"]
    m = report["measurement"]
    eff = report["effectiveness"]
    checks = report["checks"]
    out: list[str] = []

    out.append("")
    out.append(f"套期关系  {rel['id']}  {rel['name']}")
    out.append(f"类型      {rel['type_label']}    主体  {rel['entity']}    指定日  {rel['designated_on']}")
    out.append("")
    out.append("准则校验")
    for rule in report["rules"]:
        out.append(f"  {_flag(rule)} {rule['label']}：{rule['detail']}")
    out.append(f"  结论：{'可以运用套期会计' if report['eligible'] else '不得运用套期会计'}")

    out.append("")
    out.append("有效性")
    out.append(
        "  经济关系 {}   信用风险 {}   套期比率 {}".format(
            "成立" if eff["economic"] else "不成立",
            "不占主导" if eff["credit_ok"] else "占主导",
            "合理" if eff["ratio_ok"] else "失衡",
        )
    )
    out.append(f"  抵销比率 {Decimal(eff['offset']):.2%}    结论 {eff['conclusion_label']}")
    for note in eff["notes"]:
        out.append(f"  · {note}")

    out.append("")
    out.append("计量")
    rows = [
        ("套期工具变动", m["instrument_pnl"]),
        ("被套期项目变动", m["hedged_pnl"]),
        ("有效部分（储备）", m["deferred_oci"]),
        ("无效部分（损益）", m["ineffective_pnl"]),
    ]
    if Decimal(m["cost_of_hedging_oci"]) != 0:
        rows.append(("套期成本（OCI）", m["cost_of_hedging_oci"]))
    if Decimal(m["carrying_adjustment"]) != 0:
        rows.append(("账面价值调整", m["carrying_adjustment"]))
    for label, value in rows:
        out.append(f"  {_pad(label, 18)}{_fmt(value):>16}")
    for note in m["notes"]:
        out.append(f"  · {note}")

    out.append("")
    out.append("分录")
    for entry in report["entries"]:
        out.append(f"  {entry['no']}  {entry['date']}  {entry['summary']}")
        for line in entry["lines"]:
            if Decimal(line["debit"]) != 0:
                out.append(f"      借  {_pad(line['account'], 34)}{_fmt(line['debit']):>14}")
            else:
                out.append(f"      贷  {_pad(line['account'], 34)}{_fmt(line['credit']):>14}")
    if not report["entries"]:
        out.append("  （无分录）")
    out.append(
        f"  合计 借 {_fmt(checks['debit_total'])}  贷 {_fmt(checks['credit_total'])}  "
        f"{'平衡' if checks['balanced'] else '不平衡'}"
    )

    return "\n".join(out)
