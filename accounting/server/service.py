"""服务层：把数据库、计算内核和前端需要的结构拼在一起。

对外只暴露 JSON 友好的 dict，金额转 float，日期转 ISO 字符串。
"""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
from datetime import date, datetime
from decimal import Decimal

from engine import (
    Conclusion,
    HedgeRelation,
    Valuation,
    assess_effectiveness,
    build,
    build_report,
    measure,
)
from engine.journal import reclassify as journal_reclassify
from engine.ledger import amortize
from engine.models import ItemKind, JournalLine, money, ratio


def _date_of(value) -> date:
    """上游包可能给带时区的完整 ISO 时间串（集成说明承诺"时间戳截成日期"）。

    兼容 `2030-06-30` / `2030-06-30T16:00:00+08:00` / `2030-06-30 16:00:00`。
    """
    text = str(value).replace("t", "T").split("T", 1)[0].split(" ", 1)[0]
    return date.fromisoformat(text)
from engine.pricing import MarketData, revalue as price_revalue

from . import market_feed
from .accounts import load_accounts

from . import db

KIND_LABEL = {"forecast": "极可能发生的预期交易", "firm_commitment": "确定承诺",
              "asset": "已确认资产", "liability": "已确认负债", "net_investment": "境外经营净投资"}
RISK_LABEL = {"fx": "外汇风险", "interest_rate": "利率风险", "commodity": "商品价格风险", "credit": "信用风险"}
STATUS_LABEL = {"open": "未套保", "partial": "部分套保", "hedged": "已套保", "closed": "已关闭"}
INSTRUMENT_CODE = {"远期": "forward", "买入期权": "option", "互换": "swap", "期货": "futures"}
CONCLUSION_LABEL = {"effective": "有效", "rebalance": "需再平衡", "terminate": "应终止"}


def _load_relation(row: sqlite3.Row) -> HedgeRelation:
    return HedgeRelation.from_dict(json.loads(row["payload_json"]))


def _load_valuation(conn: sqlite3.Connection, relation_id: str) -> Valuation:
    row = conn.execute(
        "SELECT * FROM valuation WHERE relation_id = ? AND is_primary = 1 ORDER BY as_of DESC LIMIT 1", (relation_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"关系 {relation_id} 没有估值数据")
    spot = row["spot_component"]
    return Valuation(
        as_of=_date_of(row["as_of"]),
        instrument_fv=money(row["instrument_fv"]),
        hedged_pv=money(row["hedged_pv"]),
        spot_component=money(spot) if spot is not None else None,
    )


def _scale_label(old: str, value, currency: str) -> str:
    text = old or ""
    if re.match(r"^[A-Z]{3}\b", text):
        return f"{currency} {value:,.0f}"
    match = re.search(r"([^\d,.\s]+)\s*$", text)
    if match:
        return f"{value:,.0f} {match.group(1)}"
    return f"{value:,.0f}"


def reserve_schedule(conn: sqlite3.Connection, relation_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM reserve_ledger WHERE relation_id = ? ORDER BY period", (relation_id,)
    ).fetchall()
    return [
        {
            "period": row["period"],
            "opening": float(_yuan(row["opening_cents"])),
            "additions": float(_yuan(row["additions_cents"])),
            "reclassified": float(_yuan(row["reclassified_cents"])),
            "closing": float(_yuan(row["closing_cents"])),
        }
        for row in rows
    ]


def reserve_csv(conn: sqlite3.Connection, relation_id: str) -> str:
    rows = reserve_schedule(conn, relation_id)
    if not rows:
        raise ValueError("该关系暂无储备台账，先生成凭证")
    lines = ["期间,期初余额,本期增加,本期转出,期末余额"]
    for row in rows:
        lines.append(
            f"{row['period']},{row['opening']:.2f},{row['additions']:.2f},"
            f"{row['reclassified']:.2f},{row['closing']:.2f}"
        )
    return "\n".join(lines) + "\n"


def _tests(conn: sqlite3.Connection, relation_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM effectiveness_test WHERE relation_id = ? ORDER BY test_date DESC, id DESC",
        (relation_id,),
    ).fetchall()
    return [
        {
            "date": r["test_date"],
            "method": r["method"],
            "offset": float(r["offset_ratio"]) if r["offset_ratio"] is not None else None,
            "r2": float(r["r2"]) if r["r2"] is not None else None,
            "conclusion": r["label"] or CONCLUSION_LABEL.get(r["conclusion"], r["conclusion"]),
        }
        for r in rows
    ]


def _entries(conn: sqlite3.Connection) -> dict:
    return {}


RULE_PACKS = [
    {
        "id": "CAS24-2017",
        "name": "CAS 24（2017）套期会计",
        "effectiveFrom": "2018-01-01",
        "status": "current",
        "notes": ["三分类", "四道门槛", "再平衡", "套期成本", "净敞口仅限外汇"],
    }
]


def list_rule_packs(conn: sqlite3.Connection) -> list[dict]:
    counts = {
        r[0]: r[1]
        for r in conn.execute("SELECT rule_pack, COUNT(*) FROM hedge_relation GROUP BY rule_pack").fetchall()
    }
    return [dict(pack, relations=counts.get(pack["id"], 0)) for pack in RULE_PACKS]


def relation_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    rel = _load_relation(row)
    val = _load_valuation(conn, row["id"])
    display = json.loads(row["display_json"] or "{}")

    m = measure(rel, val)
    eff = assess_effectiveness(rel, val)
    entries, entry_meta = _entry_payload(conn, row, rel, m, val)

    status = row["status"]
    if status == "active" and eff.conclusion is Conclusion.REBALANCE:
        status = "warning"

    payload = json.loads(row["payload_json"])
    period = _period_of(val)
    reserve_value = 0.0
    if rel.type.value in ("cash_flow", "net_investment"):
        reserve_value = float(reserve_balance(conn, row["id"], period, m.deferred_oci))
    return {
        "id": row["id"],
        "name": row["name"],
        "entity": dict(conn.execute("SELECT name FROM entity WHERE id = ?", (row["entity_id"],)).fetchone() or {"name": ""})["name"],
        "type": row["type"],
        "typeLabel": {"cash_flow": "现金流量套期", "fair_value": "公允价值套期", "net_investment": "境外经营净投资套期"}[row["type"]],
        "risk": RISK_LABEL.get(row["risk"], row["risk"]),
        "pair": row["pair"],
        "status": status,
        "hedged": {
            "desc": payload["hedged"]["description"],
            "ref": payload["hedged"]["ref"],
            "kind": ItemKind(payload["hedged"]["kind"]).label,
            "amountLabel": display.get("amountLabel", ""),
            "amount": float(payload["hedged"]["notional"]),
            "currency": payload["hedged"]["currency"],
            "period": payload["hedged"]["maturity"],
            "account": payload["hedged"].get("account", ""),
        },
        "instrument": {
            "desc": payload["instrument"].get("description", ""),
            "ref": payload["instrument"]["ref"],
            "kind": display.get("instrumentKindLabel", ""),
            "notionalLabel": display.get("notionalLabel", ""),
            "notional": float(payload["instrument"]["notional"]),
            "account": payload["hedged"].get("account", ""),
            "rate": display.get("rate", ""),
            "start": payload["instrument"]["start"],
            "end": payload["instrument"]["end"],
            "counterparty": payload["instrument"]["counterparty"],
            "creditRating": display.get("creditRating", payload["instrument"].get("credit_rating", "")),
        },
        "ratio": float(row["ratio"]),
        "designatedAt": row["designated_on"],
        "method": row["method"],
        "objective": row["objective"] or "",
        "strategy": row["strategy"] or "",
        "ineffectiveReason": row["ineffective_reason"] or "",
        "ratioBasis": row["ratio_basis"] or "",
        "docStatus": {"reviewed": "已复核", "pending": "待复核", "draft": "草稿"}.get(row["doc_status"], "草稿"),
        "assessment": {
            "conclusion": eff.conclusion.label,
            "economic": eff.economic, "creditOK": eff.credit_ok, "ratioOK": eff.ratio_ok,
            "floor": str(rel.rebalancing_floor), "cap": str(rel.rebalancing_cap),
            "basis": float(val.spot_component if rel.cost_of_hedging and val.spot_component is not None else val.instrument_fv),
            "notes": list(eff.notes), "measurementNotes": list(m.notes),
        },
        "rulePack": row["rule_pack"] if "rule_pack" in row.keys() else "CAS24-2017",
        "valuation": {
            "instrumentFV": float(val.instrument_fv),
            "hedgedPV": float(val.hedged_pv),
            "effective": float(m.deferred_oci),
            "ineffective": float(m.ineffective_pnl),
            "offset": float(eff.offset),
            "reserve": reserve_value,
        },
        "tests": _tests(conn, row["id"]),
        "diagnosis": _diagnose(conn, row, rel, val, m, eff),
        "memory": relation_memory(conn, row["id"]),
        "attachments": __import__("server.attachments", fromlist=["list_for"]).list_for(
            conn, "relation", row["id"]),
        "amortization": amortization_view(conn, row["id"]),
        "entries": entries,
        "entriesMeta": entry_meta,
        "reserveRoll": reserve_roll(conn, row["id"], period),
    }




def _cents(value) -> int:
    return int((money(value) * 100).to_integral_value())


def _yuan(cents) -> Decimal:
    return (Decimal(int(cents)) / 100).quantize(Decimal("0.01"))


def _period_of(val) -> str:
    return val.as_of.strftime("%Y-%m")


def _prior_closing(conn: sqlite3.Connection, relation_id: str, period: str) -> Decimal:
    row = conn.execute(
        """SELECT closing_cents FROM reserve_ledger
           WHERE relation_id = ? AND period < ? ORDER BY period DESC LIMIT 1""",
        (relation_id, period),
    ).fetchone()
    return _yuan(row["closing_cents"]) if row else Decimal("0.00")


def sync_reserve_ledger(conn: sqlite3.Connection, relation_id: str, period: str,
                        additions, reclassified=None) -> dict:
    opening = _prior_closing(conn, relation_id, period)
    existing = conn.execute(
        "SELECT * FROM reserve_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
    ).fetchone()
    if reclassified is None:
        reclass = _yuan(existing["reclassified_cents"]) if existing else Decimal("0.00")
    else:
        reclass = money(reclassified)
    add = money(additions)
    closing = money(opening + add - reclass)
    rid = existing["id"] if existing else f"RL-{relation_id}-{period}"
    conn.execute(
        """INSERT INTO reserve_ledger
           (id, relation_id, period, opening_cents, additions_cents, reclassified_cents, closing_cents)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(relation_id, period) DO UPDATE SET
             opening_cents = excluded.opening_cents,
             additions_cents = excluded.additions_cents,
             reclassified_cents = excluded.reclassified_cents,
             closing_cents = excluded.closing_cents""",
        (rid, relation_id, period, _cents(opening), _cents(add), _cents(reclass), _cents(closing)),
    )
    return {"opening": opening, "additions": add, "reclassified": reclass, "closing": closing}


def reserve_balance(conn: sqlite3.Connection, relation_id: str, period: str, fallback) -> Decimal:
    row = conn.execute(
        "SELECT closing_cents FROM reserve_ledger WHERE relation_id = ? AND period = ?",
        (relation_id, period),
    ).fetchone()
    return _yuan(row["closing_cents"]) if row else money(fallback)


def reserve_roll(conn: sqlite3.Connection, relation_id: str, period: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM reserve_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
    ).fetchone()
    if row is None:
        return None
    return {
        "period": row["period"],
        "opening": float(_yuan(row["opening_cents"])),
        "additions": float(_yuan(row["additions_cents"])),
        "reclassified": float(_yuan(row["reclassified_cents"])),
        "closing": float(_yuan(row["closing_cents"])),
    }


ENTRY_STATUS_LABEL = {
    "draft": "草稿",
    "reviewed": "已复核",
    "posted": "已过账",
    "superseded": "已作废",
    "reversed": "已冲销",
    "preview": "试算",
}


def _persisted_entries(conn: sqlite3.Connection, relation_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM journal_entry WHERE relation_id = ? ORDER BY version DESC, no ASC",
        (relation_id,),
    ).fetchall()
    if not rows:
        return []
    latest = rows[0]["version"]
    out = []
    for entry in rows:
        if entry["version"] != latest:
            continue
        lines = conn.execute(
            "SELECT * FROM journal_line WHERE entry_id = ? ORDER BY line_no", (entry["id"],)
        ).fetchall()
        out.append(
            {
                "id": entry["id"],
                "no": entry["no"],
                "status": entry["status"],
                "version": entry["version"],
                "summary": entry["summary"],
                "lines": [
                    {
                        "code": line["account_code"] or "",
                        "account": line["account_name"],
                        "debit": float(line["debit"]),
                        "credit": float(line["credit"]),
                    }
                    for line in lines
                ],
            }
        )
    return out


def _entry_payload(conn: sqlite3.Connection, row: sqlite3.Row, rel, m, val) -> tuple[list[dict], dict]:
    persisted = _persisted_entries(conn, row["id"])
    if persisted:
        head = persisted[0]
        return persisted, {
            "status": head["status"],
            "label": ENTRY_STATUS_LABEL.get(head["status"], head["status"]),
            "version": head["version"],
            "persisted": True,
        }

    if row["status"] == "terminated":
        return [], {"status": "none", "label": "已终止，无分录", "version": 0, "persisted": False}
    if row["status"] == "pending":
        return [], {"status": "none", "label": "待复核，不生成分录", "version": 0, "persisted": False}

    entries = build(rel, m, val.as_of, accounts=load_accounts())
    preview = [
        {
            "id": None,
            "no": e.no,
            "status": "preview",
            "version": 0,
            "summary": e.summary,
            "lines": [
                {
                    "code": line.code,
                    "account": line.account,
                    "debit": float(line.debit),
                    "credit": float(line.credit),
                }
                for line in e.lines
            ],
        }
        for e in entries
    ]
    return preview, {"status": "preview", "label": "试算，未生成凭证", "version": 0, "persisted": False}


def _add_months(value: date, months: int) -> date:
    import calendar

    year = value.year + (value.month - 1 + months) // 12
    month = (value.month - 1 + months) % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def amortization_view(conn: sqlite3.Connection, relation_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM amortization_schedule WHERE relation_id = ? ORDER BY seq", (relation_id,)
    ).fetchall()
    return [
        {
            "period": r["period"],
            "seq": r["seq"],
            "opening": float(_yuan(r["opening_cents"])),
            "interest": float(_yuan(r["interest_cents"])),
            "amortization": float(_yuan(r["amortization_cents"])),
            "closing": float(_yuan(r["closing_cents"])),
            "booked": bool(r["booked"]),
        }
        for r in rows
    ]


def build_amortization(conn: sqlite3.Connection, relation_id: str, user: dict,
                       rate=None, months=None) -> list[dict]:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["type"] != "fair_value":
        raise ValueError("只有公允价值套期需要摊销账面调整")

    rel = _load_relation(row)
    if "存货" in (rel.hedged.account or ""):
        raise ValueError("存货类被套期项目不适用摊销，销售时直接结转成本")
    terms = rel.instrument.terms
    if rate is None and "amort_rate" in terms:
        rate = terms["amort_rate"]
    if months is None and "amort_months" in terms:
        months = terms["amort_months"]
    if rate in (None, "") or months in (None, ""):
        raise ValueError("缺少摊销参数：请填写年利率和摊销月数，或在合约条款中配置")

    try:
        annual_rate = Decimal(str(rate))
        month_count = int(months)
    except Exception as exc:
        raise ValueError("摊销参数格式错误：利率为小数，月数为整数") from exc
    if not (Decimal("0") < annual_rate <= Decimal("1")):
        raise ValueError("年利率必须在 0 到 1 之间，例如 5% 填 0.05")
    if not (1 <= month_count <= 360):
        raise ValueError("摊销月数必须在 1 到 360 之间")

    booked = conn.execute(
        "SELECT COUNT(*) FROM amortization_schedule WHERE relation_id = ? AND booked = 1", (relation_id,)
    ).fetchone()[0]
    if booked:
        raise ValueError("摊销已开始，不能重建计划")

    val = _load_valuation(conn, relation_id)
    adjustment = measure(rel, val).carrying_adjustment
    if adjustment == 0:
        raise ValueError("本期没有账面调整，无需摊销")

    months = month_count
    rate = annual_rate / 12
    schedule = amortize(adjustment, rate, months)

    conn.execute("DELETE FROM amortization_schedule WHERE relation_id = ?", (relation_id,))
    for item in schedule:
        period = _add_months(val.as_of, item["period"] - 1).strftime("%Y-%m")
        conn.execute(
            """INSERT INTO amortization_schedule
               (id, relation_id, period, seq, opening_cents, interest_cents,
                amortization_cents, closing_cents, booked)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)""",
            (f"AM-{relation_id}-{item['period']}", relation_id, period, item["period"],
             _cents(item["opening"]), _cents(item["interest"]),
             _cents(item["amortization"]), _cents(item["closing"])),
        )

    add_audit(conn, user["name"], "建立摊销计划", relation_id,
              f"{months} 期，期初 {adjustment:,.2f}，月利率 {rate}")
    conn.commit()
    return amortization_view(conn, relation_id)


def _book_amortization(conn: sqlite3.Connection, rel, period: str, as_of: date) -> None:
    row = conn.execute(
        "SELECT * FROM amortization_schedule WHERE relation_id = ? AND period = ? AND booked = 0",
        (rel.id, period),
    ).fetchone()
    if row is None:
        return

    amount = _yuan(row["amortization_cents"])
    if amount != 0:
        accts = load_accounts()
        pl = accts["pl_fv"]
        asset_name = rel.hedged.account
        if amount > 0:
            lines = [JournalLine(pl.name, debit=money(amount), code=pl.code),
                     JournalLine(asset_name, credit=money(amount))]
        else:
            lines = [JournalLine(asset_name, debit=money(-amount)),
                     JournalLine(pl.name, credit=money(-amount), code=pl.code)]
        eid = f"JE-{rel.id}-{period.replace('-', '')}-A{row['seq']}"
        conn.execute(
            """INSERT INTO journal_entry
               (id, relation_id, period, entry_date, no, entry_type, summary, status, version, source_json)
               VALUES (?, ?, ?, ?, ?, 'amortization', ?, 'draft', 1, NULL)""",
            (eid, rel.id, period, as_of.isoformat(), f"记-{row['seq'] + 2:02d}",
             "摊销被套期项目账面调整"),
        )
        for line_no, line in enumerate(lines, start=1):
            conn.execute(
                """INSERT INTO journal_line
                   (id, entry_id, line_no, account_code, account_name, debit, credit)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (f"{eid}-{line_no}", eid, line_no, line.code, line.account,
                 str(line.debit), str(line.credit)),
            )

    conn.execute("UPDATE amortization_schedule SET booked = 1 WHERE id = ?", (row["id"],))


def generate_entries(conn: sqlite3.Connection, relation_id: str, user: dict) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] not in ("active", "warning", "rebalancing"):
        raise ValueError("只有生效的关系可以生成凭证")

    rel = _load_relation(row)
    val = _load_valuation(conn, relation_id)
    if float(val.instrument_fv) == 0 and float(val.hedged_pv) == 0:
        raise ValueError("本期估值为零，不能生成凭证")
    period_start = f"{val.as_of.strftime('%Y-%m')}-01"
    test = conn.execute(
        "SELECT 1 FROM effectiveness_test WHERE relation_id = ? AND test_date >= ? LIMIT 1",
        (relation_id, period_start),
    ).fetchone()
    if test is None:
        raise ValueError("本期尚未运行有效性测试，不能生成凭证")

    m = measure(rel, val)
    entries = build(rel, m, val.as_of, accounts=load_accounts())
    if not entries:
        raise ValueError("本期没有可生成的分录")

    period = val.as_of.strftime("%Y-%m")
    if _period_closed(conn, period):
        raise ValueError("本期已关账，不能生成或重算凭证")
    existing = conn.execute(
        "SELECT * FROM journal_entry WHERE relation_id = ? AND period = ? AND entry_type = 'period'",
        (relation_id, period),
    ).fetchall()
    if any(e["status"] in ("reviewed", "posted") for e in existing):
        raise ValueError("凭证已复核或已过账，不能重算")

    version = max([e["version"] for e in existing], default=0) + 1
    if existing:
        conn.execute(
            "UPDATE journal_entry SET status = 'superseded' WHERE relation_id = ? AND period = ? AND entry_type = 'period'",
            (relation_id, period),
        )

    source = json.dumps(
        {
            "valuation": {
                "as_of": val.as_of.isoformat(),
                "instrument_fv": str(val.instrument_fv),
                "hedged_pv": str(val.hedged_pv),
            },
            "measurement": {
                "deferred_oci": str(m.deferred_oci),
                "ineffective_pnl": str(m.ineffective_pnl),
            },
        },
        ensure_ascii=False,
    )

    stem = f"JE-{relation_id}-{period.replace('-', '')}-{version}"
    for idx, entry in enumerate(entries, start=1):
        eid = f"{stem}-{idx}"
        conn.execute(
            """INSERT INTO journal_entry
               (id, relation_id, period, entry_date, no, entry_type, summary, status, version, source_json)
               VALUES (?, ?, ?, ?, ?, 'period', ?, 'draft', ?, ?)""",
            (eid, relation_id, period, val.as_of.isoformat(), entry.no, entry.summary, version, source),
        )
        for line_no, line in enumerate(entry.lines, start=1):
            conn.execute(
                """INSERT INTO journal_line
                   (id, entry_id, line_no, account_code, account_name, debit, credit)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (f"{eid}-{line_no}", eid, line_no, line.code, line.account,
                 str(line.debit), str(line.credit)),
            )

    if rel.type.value == "fair_value":
        _book_amortization(conn, rel, period, val.as_of)
    else:
        sync_reserve_ledger(conn, relation_id, period, m.deferred_oci)

    add_audit(conn, user["name"], "生成凭证", relation_id,
              f"版本 v{version}，{len(entries)} 张凭证")
    conn.commit()
    return get_relation(conn, relation_id)


def reclassify_reserve(conn: sqlite3.Connection, relation_id: str, amount, target: str, user: dict) -> dict:
    if target not in ("inventory", "pl"):
        raise ValueError("target 只能是 inventory 或 pl")
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] not in ("active", "warning", "rebalancing"):
        raise ValueError("只有生效的关系可以结转储备")

    rel = _load_relation(row)
    val = _load_valuation(conn, relation_id)
    m = measure(rel, val)
    period = _period_of(val)
    if _period_closed(conn, period):
        raise ValueError("本期已关账，不能结转储备")

    ledger = conn.execute(
        "SELECT * FROM reserve_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
    ).fetchone()
    if ledger is None:
        sync_reserve_ledger(conn, relation_id, period, m.deferred_oci)
        ledger = conn.execute(
            "SELECT * FROM reserve_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
        ).fetchone()

    closing = _yuan(ledger["closing_cents"])
    amt = money(amount)
    if amt <= 0:
        raise ValueError("结转金额必须大于零")
    if amt > closing:
        raise ValueError(f"结转金额不能超过储备余额 {closing}")

    entry = journal_reclassify(amt, target, val.as_of, accounts=load_accounts())
    if entry is None:
        raise ValueError("没有可结转的金额")

    count = conn.execute(
        "SELECT COUNT(*) FROM journal_entry WHERE relation_id = ? AND period = ? AND entry_type = 'reclass'",
        (relation_id, period),
    ).fetchone()[0]
    eid = f"JE-{relation_id}-{period.replace('-', '')}-R{count + 1}"
    conn.execute(
        """INSERT INTO journal_entry
           (id, relation_id, period, entry_date, no, entry_type, summary, status, version, source_json)
           VALUES (?, ?, ?, ?, ?, 'reclass', ?, 'draft', 1, NULL)""",
        (eid, relation_id, period, val.as_of.isoformat(), f"记-{count + 2:02d}", entry.summary),
    )
    for line_no, line in enumerate(entry.lines, start=1):
        conn.execute(
            """INSERT INTO journal_line
               (id, entry_id, line_no, account_code, account_name, debit, credit)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (f"{eid}-{line_no}", eid, line_no, line.code, line.account,
             str(line.debit), str(line.credit)),
        )

    sync_reserve_ledger(
        conn, relation_id, period, _yuan(ledger["additions_cents"]),
        _yuan(ledger["reclassified_cents"]) + amt,
    )
    add_audit(conn, user["name"], "结转储备", relation_id, f"结转 {amt}，目标 {target}")
    conn.commit()
    return get_relation(conn, relation_id)


def review_entries(conn: sqlite3.Connection, relation_id: str, user: dict) -> dict:
    val = _load_valuation(conn, relation_id)
    if _period_closed(conn, _period_of(val)):
        raise ValueError("本期已关账，不能复核凭证")
    rows = conn.execute(
        "SELECT * FROM journal_entry WHERE relation_id = ? AND status = 'draft'", (relation_id,)
    ).fetchall()
    if not rows:
        raise ValueError("没有待复核的凭证")
    conn.execute(
        "UPDATE journal_entry SET status = 'reviewed' WHERE relation_id = ? AND status = 'draft'",
        (relation_id,),
    )
    add_audit(conn, user["name"], "复核凭证", relation_id, f"{len(rows)} 张凭证")
    conn.commit()
    return get_relation(conn, relation_id)


def _scope_for(conn: sqlite3.Connection, user: dict | None) -> set[str] | None:
    if user and user.get("role") not in ("admin", "auditor"):
        from . import auth

        ids = set(auth.entity_ids(conn, user["id"]))
        if ids:
            return ids
    return None


def _relation_rows(conn: sqlite3.Connection, entity_ids: set[str] | None = None) -> list[sqlite3.Row]:
    order = db.app_meta(conn, "relationOrder") or []
    if entity_ids:
        placeholders = ",".join("?" for _ in entity_ids)
        rows = conn.execute(
            f"SELECT * FROM hedge_relation WHERE entity_id IN ({placeholders})",
            tuple(sorted(entity_ids)),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM hedge_relation").fetchall()
    rank = {rid: i for i, rid in enumerate(order)}
    return sorted(rows, key=lambda r: (rank.get(r["id"], 999), r["id"]))


def bootstrap(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    scope = _scope_for(conn, user)
    relations = [relation_dict(conn, row) for row in _relation_rows(conn, scope)]
    active = [r for r in relations if r["status"] != "terminated"]

    exposures = []
    exposure_sql = "SELECT * FROM exposure ORDER BY id"
    exposure_params: tuple = ()
    if scope:
        exposure_sql = f"SELECT * FROM exposure WHERE entity_id IN ({','.join('?' for _ in scope)}) ORDER BY id"
        exposure_params = tuple(sorted(scope))
    for row in conn.execute(exposure_sql, exposure_params).fetchall():
        display = json.loads(row["display_json"] or "{}")
        exposures.append(
            {
                "id": row["id"],
                "desc": row["description"],
                "ref": row["ref"],
                "risk": RISK_LABEL.get(row["risk"], row["risk"]),
                "pair": display.get("pair", row["currency"]),
                "amountLabel": display.get("amountLabel", ""),
                "amount": float(row["notional"]),
                "currency": row["currency"],
                "date": row["maturity"],
                "kind": KIND_LABEL.get(row["kind"], row["kind"]),
                "hedgedPct": float(row["hedged_pct"]),
                "relationId": display.get("relationId"),
                "status": STATUS_LABEL.get(row["status"], row["status"]),
            }
        )

    alert_rows = conn.execute("SELECT * FROM alert ORDER BY id").fetchall()
    if scope:
        allowed = {r["id"] for r in conn.execute(
            f"SELECT id FROM hedge_relation WHERE entity_id IN ({','.join('?' for _ in scope)})",
            tuple(sorted(scope)),
        ).fetchall()}
        alert_rows = [a for a in alert_rows if a["relation_id"] in allowed]

    alerts = [
        {
            "level": a["level"],
            "relationId": a["relation_id"],
            "title": a["title"],
            "desc": a["description"],
            "meta": a["meta"],
            "action": a["action"],
        }
        for a in alert_rows
    ]

    disclosure = _disclosure(conn, relations)

    logs = [
        {
            "time": l["created_at"],
            "user": l["actor"],
            "action": l["action"],
            "target": l["object_id"],
            "detail": l["detail"] or "",
        }
        for l in conn.execute("SELECT * FROM audit_log ORDER BY created_at DESC, id DESC").fetchall()
    ]

    return {
        "meta": db.app_meta(conn, "meta"),
        "mode": __import__("server.mode", fromlist=["current"]).current(),
        "market": market_meta(conn),
        "closing": closing_checklist(conn, user),
        "gl": reconcile_gl(conn),
        "valuationCheck": reconcile_valuations(conn, None, user),
        "quality": data_quality(conn, user),
        "rulePacks": list_rule_packs(conn),
        "consolidation": consolidation(conn, user),
        "netExposures": net_exposures(conn, user),
        "imports": __import__("server.batches", fromlist=["list_batches"]).list_batches(conn),
        "glPostBatches": __import__("server.gl_post", fromlist=["list_batches"]).list_batches(conn),
        "users": list_users(conn) if user and user.get("role") == "admin" else [],
        "entities": list_entities(conn) if user and user.get("role") == "admin" else [],
        "relations": relations,
        "exposures": exposures,
        "alerts": alerts,
        "disclosure": disclosure,
        "logs": logs,
        "trend": db.app_meta(conn, "trend"),
        "trendLabels": db.app_meta(conn, "trendLabels"),
        "stats": {
            "activeRelations": len(active),
            "reserve": sum(r["valuation"]["reserve"] for r in active),
            "ineffective": sum(r["valuation"]["ineffective"] for r in active),
            "instrumentFv": sum(abs(r["valuation"]["instrumentFV"]) for r in active),
        },
    }


def _disclosure(conn: sqlite3.Connection, relations: list[dict]) -> list[dict]:
    reserve = sum(r["valuation"]["reserve"] for r in relations if r["status"] != "terminated")
    ineffective = sum(r["valuation"]["ineffective"] for r in relations if r["status"] != "terminated")
    instrument_fv = sum(abs(r["valuation"]["instrumentFV"]) for r in relations if r["status"] != "terminated")

    overrides = {"D-05": round(instrument_fv, 2), "D-06": round(reserve, 2), "D-07": round(ineffective, 2)}
    items = []
    for row in conn.execute("SELECT * FROM disclosure_item ORDER BY code").fetchall():
        is_text = row["value_text"] is not None
        value = row["value_text"] if is_text else float(row["value_num"] or 0)
        if row["code"] in overrides:
            value = overrides[row["code"]]
        items.append(
            {
                "item": row["label"],
                "standard": row["standard"],
                "type": "text" if is_text else "money",
                "value": value,
                "source": row["source"],
                "check": "ok" if row["checked"] else "warn",
            }
        )
    return items


def get_relation(conn: sqlite3.Connection, relation_id: str) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    return relation_dict(conn, row)


def add_audit(conn: sqlite3.Connection, actor: str, action: str, object_id: str, detail: str) -> None:
    from . import audit

    audit.append(conn, actor, action, "relation", object_id, detail)


def run_test(conn: sqlite3.Connection, relation_id: str, actor: str = "陈可") -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)

    if row["status"] == "pending":
        raise ValueError("关系待复核，审批通过后才能运行测试")

    val = _load_valuation(conn, relation_id)
    if float(val.instrument_fv) == 0 and float(val.hedged_pv) == 0:
        raise ValueError("本期估值为零，请先导入估值或按市场重估")

    rel = _load_relation(row)
    val = _load_valuation(conn, relation_id)
    eff = assess_effectiveness(rel, val)
    m = measure(rel, val)

    conn.execute(
        """INSERT INTO effectiveness_test
           (id, relation_id, test_date, method, economic_ok, credit_ok, ratio_ok,
            offset_ratio, ineffective, conclusion, label)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            f"T-{relation_id}-{datetime.now().strftime('%H%M%S%f')}", relation_id, val.as_of.isoformat(),
            rel.method, 1 if eff.economic else 0, 1 if eff.credit_ok else 0, 1 if eff.ratio_ok else 0,
            float(eff.offset), float(m.ineffective_pnl), eff.conclusion.value, eff.conclusion.label,
        ),
    )
    add_audit(conn, actor, "运行有效性测试", relation_id,
              f"抵销比率 {float(eff.offset):.2%}，结论{eff.conclusion.label}")
    conn.commit()
    return get_relation(conn, relation_id)


def create_relation(conn: sqlite3.Connection, payload: dict, actor: str = "陈可") -> dict:
    exposure = conn.execute("SELECT * FROM exposure WHERE id = ?", (payload.get("exposureId"),)).fetchone()
    if exposure is None:
        raise ValueError("敞口不存在")
    display = json.loads(exposure["display_json"] or "{}")

    as_of = (db.app_meta(conn, "meta") or {}).get("asOf", date.today().isoformat())
    rows = conn.execute("SELECT id FROM hedge_relation WHERE id LIKE 'H-2026-%'").fetchall()
    seq = max([int(r["id"].split("-")[-1]) for r in rows] + [50]) + 1
    rel_id = f"H-2026-{seq:03d}"

    hedge_type = payload.get("hedgeType", "cash_flow")
    if hedge_type not in ("cash_flow", "fair_value"):
        raise ValueError("套期类型只能是现金流量套期或公允价值套期")
    if hedge_type == "fair_value" and exposure["kind"] not in ("asset", "liability"):
        raise ValueError("公允价值套期的被套期项目必须是已确认资产或负债")

    notional = float(payload.get("notional") or exposure["notional"])
    kind_label = payload.get("type", "远期")
    kind = INSTRUMENT_CODE.get(kind_label, "forward")
    ratio = round(notional / float(exposure["notional"]), 4)
    ref = f"NEW-{rel_id}"

    account = payload.get("account") or ""
    if not account:
        if exposure["kind"] == "asset":
            account = "存货" if exposure["risk"] == "commodity" else "贷款"
        elif exposure["kind"] == "liability":
            account = "借款"
        else:
            account = "被套期项目"

    terms = {}
    if payload.get("amortRate") not in (None, ""):
        terms["amort_rate"] = str(payload["amortRate"])
    if payload.get("amortMonths") not in (None, ""):
        terms["amort_months"] = str(payload["amortMonths"])

    relation = {
        "id": rel_id,
        "name": f"{exposure['description']}套期",
        "entity": dict(conn.execute("SELECT name FROM entity WHERE id = ?", (exposure["entity_id"],)).fetchone())["name"],
        "type": hedge_type,
        "hedged": {
            "ref": exposure["ref"],
            "description": exposure["description"],
            "kind": exposure["kind"],
            "notional": float(exposure["notional"]),
            "currency": exposure["currency"],
            "maturity": exposure["maturity"],
            "risk": exposure["risk"],
            "account": account,
            "is_probable": True,
        },
        "instrument": {
            "ref": ref,
            "description": f"{kind_label}合约",
            "kind": kind,
            "notional": notional,
            "currency": exposure["currency"],
            "start": as_of,
            "end": exposure["maturity"],
            "counterparty": payload.get("counterparty", "中国银行宁波分行"),
            "credit_rating": "AA+",
            "terms": terms,
        },
        "ratio": ratio,
        "designated_on": as_of,
        "method": "美元抵销法 + 基差分析" if hedge_type == "fair_value" else "定性经济关系分析 + 美元抵销法",
        "correlation": 0.95,
    }

    conn.execute(
        """INSERT INTO instrument
           (id, ref, kind, notional, currency, start_date, end_date, counterparty,
            credit_rating, is_derivative, is_written_option, description)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'AA+', 1, 0, ?)""",
        (ref, ref, kind, notional, exposure["currency"], as_of, exposure["maturity"],
         payload.get("counterparty", "中国银行宁波分行"), f"{kind_label}合约"),
    )
    conn.execute(
        """INSERT INTO hedge_relation
           (id, name, entity_id, type, status, exposure_id, instrument_id, ratio,
            designated_on, method, risk, pair, objective, strategy,
            ineffective_reason, ratio_basis, payload_json, display_json,
            doc_complete, doc_status, version)
           VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'pending', 1)""",
        (
            rel_id, relation["name"], exposure["entity_id"], hedge_type, exposure["id"], ref, ratio,
            as_of, relation["method"], exposure["risk"], display.get("pair", exposure["currency"]),
            f"对冲{exposure['description']}的{RISK_LABEL.get(exposure['risk'], exposure['risk'])}。",
            f"按敞口金额 {notional:,.0f} 指定{kind_label}，期限与敞口到期日匹配。",
            "工具与项目的期限或点数存在小幅差异。",
            f"工具名义金额 {notional:,.0f} 与敞口 {float(exposure['notional']):,.0f} 之比为 {ratio}。",
            json.dumps(relation, ensure_ascii=False),
            json.dumps({"amountLabel": display.get("amountLabel", ""), "notionalLabel": f"{notional:,.0f}",
                        "rate": payload.get("rate", ""), "instrumentKindLabel": kind_label,
                        "creditRating": "AA+"}, ensure_ascii=False),
        ),
    )
    conn.execute(
        """INSERT INTO valuation (id, relation_id, as_of, instrument_fv, hedged_pv)
           VALUES (?, ?, ?, 0, 0)""",
        (f"V-{rel_id}", rel_id, as_of),
    )
    conn.execute(
        "UPDATE exposure SET hedged_pct = ?, status = ?, display_json = ? WHERE id = ?",
        (
            min(1.0, ratio),
            "hedged" if ratio >= 0.999 else "partial",
            json.dumps({**display, "relationId": rel_id}, ensure_ascii=False),
            exposure["id"],
        ),
    )
    add_audit(conn, actor, "指定套期关系", rel_id, f"新建于 {as_of}，待复核")
    conn.commit()
    return get_relation(conn, rel_id)



EXPORT_HEADER = ["凭证号", "日期", "期间", "摘要", "关系编号", "科目编码", "科目名称", "借方", "贷方"]


def export_entries_csv(conn: sqlite3.Connection, period: str | None = None,
                       relation_id: str | None = None) -> tuple[str, int, int]:
    """导出已复核或已过账的凭证，返回 (CSV 文本, 空编码行数, 行数)。"""
    where = ["e.status IN ('reviewed','posted')"]
    params: list = []
    if relation_id:
        where.append("e.relation_id = ?")
        params.append(relation_id)
    if period:
        where.append("e.period = ?")
        params.append(period)

    sql = (
        "SELECT e.no, e.entry_date, e.period, e.summary, e.relation_id, "
        "l.account_code, l.account_name, l.debit, l.credit "
        "FROM journal_entry e JOIN journal_line l ON l.entry_id = e.id "
        "WHERE " + " AND ".join(where) +
        " ORDER BY e.period, e.relation_id, e.no, l.line_no"
    )
    rows = conn.execute(sql, params).fetchall()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(EXPORT_HEADER)
    warnings = 0
    for row in rows:
        code = (row["account_code"] or "").strip()
        if not code:
            warnings += 1
        writer.writerow([
            row["no"], row["entry_date"], row["period"], row["summary"], row["relation_id"],
            code, row["account_name"],
            f"{Decimal(str(row['debit'])):.2f}", f"{Decimal(str(row['credit'])):.2f}",
        ])
    return buffer.getvalue(), warnings, len(rows)


def _period_closed(conn: sqlite3.Connection, period: str) -> bool:
    row = conn.execute("SELECT status FROM period_close WHERE period = ?", (period,)).fetchone()
    return bool(row and row["status"] == "closed")


INSTRUMENT_HEADER = ["合约号", "类型", "名义金额", "币种", "起始日", "到期日", "对手方", "信用评级", "描述"]
INSTRUMENT_KIND_MAP = {
    "远期": "forward",
    "期权": "option",
    "互换": "swap",
    "期货": "futures",
    "非衍生工具": "non_derivative",
}


def instrument_template_csv() -> str:
    return ",".join(INSTRUMENT_HEADER) + "\n"


def parse_instrument_csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValueError("合约文件为空或缺少表头")
    fields = [f.strip() for f in reader.fieldnames]
    missing = [h for h in INSTRUMENT_HEADER if h not in fields]
    if missing:
        raise ValueError("缺少列：" + "、".join(missing))

    rows, errors, seen = [], [], set()
    for line_no, raw in enumerate(reader, start=2):
        if not any((v or "").strip() for v in raw.values()):
            continue

        def get(key):
            return (raw.get(key) or "").strip()

        ref = get("合约号")
        if not ref:
            errors.append(f"第 {line_no} 行缺少合约号")
            continue
        if ref in seen:
            errors.append(f"第 {line_no} 行合约号重复：{ref}")
            continue
        seen.add(ref)

        kind_label = get("类型")
        if kind_label not in INSTRUMENT_KIND_MAP:
            errors.append(f"第 {line_no} 行类型不支持：{kind_label}")
            continue

        currency = get("币种").upper()
        if len(currency) != 3 or not currency.isalpha():
            errors.append(f"第 {line_no} 行币种不合法：{currency}")
            continue

        try:
            notional = money(get("名义金额"))
            start = date.fromisoformat(get("起始日"))
            end = date.fromisoformat(get("到期日"))
        except Exception:
            errors.append(f"第 {line_no} 行金额或日期格式错误")
            continue
        if notional <= 0:
            errors.append(f"第 {line_no} 行名义金额必须大于零")
            continue
        if end <= start:
            errors.append(f"第 {line_no} 行到期日必须晚于起始日")
            continue

        rows.append({
            "ref": ref,
            "kind": INSTRUMENT_KIND_MAP[kind_label],
            "kind_label": kind_label,
            "notional": notional,
            "currency": currency,
            "start": start,
            "end": end,
            "counterparty": get("对手方") or "未填写",
            "rating": get("信用评级") or "AA",
            "description": get("描述") or f"{kind_label}合约",
        })

    if errors:
        raise ValueError("；".join(errors))
    if not rows:
        raise ValueError("合约文件没有数据行")
    return rows


def import_instruments(conn: sqlite3.Connection, rows: list[dict], user: dict) -> dict:
    from . import batches

    created = updated = 0
    restores: list[dict] = []
    deletes: list[dict] = []
    for row in rows:
        existing = conn.execute("SELECT * FROM instrument WHERE id = ?", (row["ref"],)).fetchone()
        if existing:
            restores.append({"table": "instrument", "row": dict(existing)})
        else:
            deletes.append({"table": "instrument", "id": row["ref"]})
        is_derivative = 0 if row["kind"] == "non_derivative" else 1
        if existing:
            conn.execute(
                """UPDATE instrument
                   SET kind = ?, notional = ?, currency = ?, start_date = ?, end_date = ?,
                       counterparty = ?, credit_rating = ?, is_derivative = ?, description = ?
                   WHERE id = ?""",
                (row["kind"], str(row["notional"]), row["currency"], row["start"].isoformat(),
                 row["end"].isoformat(), row["counterparty"], row["rating"], is_derivative,
                 row["description"], row["ref"]),
            )
            updated += 1
        else:
            conn.execute(
                """INSERT INTO instrument
                   (id, ref, kind, notional, currency, start_date, end_date, counterparty,
                    credit_rating, is_derivative, is_written_option, description)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)""",
                (row["ref"], row["ref"], row["kind"], str(row["notional"]), row["currency"],
                 row["start"].isoformat(), row["end"].isoformat(), row["counterparty"],
                 row["rating"], is_derivative, row["description"]),
            )
            created += 1

    batch_id = batches.record(conn, "instrument", user,
                              {"created": created, "updated": updated},
                              deletes, restores)
    add_audit(conn, user["name"], "导入合约", "INSTRUMENT",
              f"新增 {created}，更新 {updated}，共 {len(rows)} 行，批次 {batch_id}")
    conn.commit()
    return {"created": created, "updated": updated, "total": len(rows), "batchId": batch_id}


def net_exposures(conn: sqlite3.Connection, user: dict | None = None) -> list[dict]:
    scope = _scope_for(conn, user)
    if scope:
        placeholders = ",".join("?" for _ in scope)
        rows = conn.execute(
            f"""SELECT * FROM exposure WHERE risk = 'fx' AND status != 'closed'
                AND entity_id IN ({placeholders}) ORDER BY currency, maturity""",
            tuple(sorted(scope)),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM exposure WHERE risk = 'fx' AND status != 'closed' ORDER BY currency, maturity"
        ).fetchall()
    buckets: dict[tuple, dict] = {}
    for row in rows:
        display = json.loads(row["display_json"] or "{}")
        direction = display.get("direction") or ("付" if row["kind"] == "liability" else "收")
        bucket = row["maturity"][:7]
        key = (row["currency"], bucket)
        item = buckets.get(key)
        if item is None:
            item = {"currency": row["currency"], "bucket": bucket, "inflow": 0.0,
                    "outflow": 0.0, "count": 0, "ids": []}
            buckets[key] = item
        amount = float(row["notional"])
        if direction == "付":
            item["outflow"] += amount
        else:
            item["inflow"] += amount
        item["count"] += 1
        item["ids"].append(row["id"])

    result = []
    for item in buckets.values():
        item["net"] = round(item["inflow"] - item["outflow"], 2)
        result.append(item)
    return sorted(result, key=lambda x: (x["currency"], x["bucket"]))


def list_instruments(conn: sqlite3.Connection) -> list[dict]:
    return [
        {
            "ref": r["ref"],
            "kind": r["kind"],
            "notional": float(r["notional"]),
            "currency": r["currency"],
            "start": r["start_date"],
            "end": r["end_date"],
            "counterparty": r["counterparty"],
            "rating": r["credit_rating"],
            "description": r["description"] or "",
        }
        for r in conn.execute("SELECT * FROM instrument ORDER BY ref").fetchall()
    ]


EXPOSURE_HEADER = ["主体", "单据号", "描述", "类型", "风险", "币种", "金额", "单位", "标的", "到期日", "是否极可能"]
KIND_MAP = {
    "已确认资产": "asset",
    "已确认负债": "liability",
    "确定承诺": "firm_commitment",
    "极可能发生的预期交易": "forecast",
    "境外经营净投资": "net_investment",
}
RISK_MAP = {"外汇风险": "fx", "利率风险": "interest_rate", "商品价格风险": "commodity", "信用风险": "credit"}


def exposure_template_csv() -> str:
    return ",".join(EXPOSURE_HEADER + ["方向"]) + "\n"


def parse_exposure_csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValueError("敞口文件为空或缺少表头")
    fields = [f.strip() for f in reader.fieldnames]
    missing = [h for h in EXPOSURE_HEADER if h not in fields]
    if missing:
        raise ValueError("缺少列：" + "、".join(missing))

    rows, errors, seen = [], [], set()
    for line_no, raw in enumerate(reader, start=2):
        if not any((v or "").strip() for v in raw.values()):
            continue

        def get(key):
            return (raw.get(key) or "").strip()

        ref = get("单据号")
        if not ref:
            errors.append(f"第 {line_no} 行缺少单据号")
            continue
        if ref in seen:
            errors.append(f"第 {line_no} 行单据号重复：{ref}")
            continue
        seen.add(ref)

        kind_label, risk_label = get("类型"), get("风险")
        if kind_label not in KIND_MAP:
            errors.append(f"第 {line_no} 行类型不支持：{kind_label}")
            continue
        if risk_label not in RISK_MAP:
            errors.append(f"第 {line_no} 行风险不支持：{risk_label}")
            continue

        currency = get("币种").upper()
        if len(currency) != 3 or not currency.isalpha():
            errors.append(f"第 {line_no} 行币种不合法：{currency}")
            continue

        try:
            amount = money(get("金额"))
            maturity = date.fromisoformat(get("到期日"))
        except Exception:
            errors.append(f"第 {line_no} 行金额或日期格式错误")
            continue
        if amount <= 0:
            errors.append(f"第 {line_no} 行金额必须大于零")
            continue

        direction = get("方向")
        if direction and direction not in ("收", "付"):
            errors.append(f"第 {line_no} 行方向只能填收或付")
            continue
        if not direction:
            direction = "付" if KIND_MAP[kind_label] in ("liability",) else "收"

        probable = get("是否极可能") or "是"
        if probable not in ("是", "否"):
            errors.append(f"第 {line_no} 行“是否极可能”只能填是或否")
            continue

        rows.append({
            "entity": get("主体"),
            "ref": ref,
            "description": get("描述") or ref,
            "kind": KIND_MAP[kind_label],
            "kind_label": kind_label,
            "risk": RISK_MAP[risk_label],
            "currency": currency,
            "amount": amount,
            "unit": get("单位"),
            "pair": get("标的"),
            "maturity": maturity,
            "is_probable": 1 if probable == "是" else 0,
            "direction": direction,
        })

    if errors:
        raise ValueError("；".join(errors))
    if not rows:
        raise ValueError("敞口文件没有数据行")
    return rows


def import_exposures(conn: sqlite3.Connection, rows: list[dict], user: dict) -> dict:
    names = {r["entity"] for r in rows}
    known = {r["name"] for r in conn.execute("SELECT name FROM entity").fetchall()}
    missing = names - known
    if missing:
        raise ValueError("主体不存在：" + "、".join(sorted(missing)))

    scope = _scope_for(conn, user)
    if scope:
        allowed_names = {
            r["name"] for r in conn.execute(
                f"SELECT name FROM entity WHERE id IN ({','.join('?' for _ in scope)})",
                tuple(sorted(scope)),
            ).fetchall()
        }
        outside = names - allowed_names
        if outside:
            raise ValueError(
                "主体不在你的数据范围：" + "、".join(sorted(outside))
                + "；请让管理员在系统设置里分配主体，或改用管理员账号导入"
            )

    entity_ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM entity").fetchall()}
    next_seq = 1
    for row in conn.execute("SELECT id FROM exposure WHERE id LIKE 'EXP-%'").fetchall():
        suffix = row["id"].split("-")[-1]
        if suffix.isdigit():
            next_seq = max(next_seq, int(suffix) + 1)

    from . import batches

    created = updated = 0
    restores: list[dict] = []
    deletes: list[dict] = []
    for row in rows:
        existing = conn.execute("SELECT * FROM exposure WHERE ref = ?", (row["ref"],)).fetchone()
        if existing:
            restores.append({"table": "exposure", "row": dict(existing)})
        display = json.loads(existing["display_json"] or "{}") if existing else {}
        display.update({
            "desc": row["description"],
            "pair": row["pair"] or (f"{row['currency']}/CNY" if row["risk"] == "fx" else row["description"]),
            "amountLabel": f"{row['amount']:,.0f} {row['unit']}" if row["unit"] else f"{row['currency']} {row['amount']:,.2f}",
            "direction": row["direction"],
        })
        payload = json.dumps(display, ensure_ascii=False)

        if existing:
            conn.execute(
                """UPDATE exposure
                   SET entity_id = ?, description = ?, kind = ?, risk = ?, currency = ?,
                       notional = ?, maturity = ?, is_probable = ?, display_json = ?
                   WHERE id = ?""",
                (entity_ids[row["entity"]], row["description"], row["kind"], row["risk"],
                 row["currency"], str(row["amount"]), row["maturity"].isoformat(), row["is_probable"],
                 payload, existing["id"]),
            )
            updated += 1
        else:
            exp_id = f"EXP-2026-{next_seq:03d}"
            deletes.append({"table": "exposure", "id": exp_id})
            next_seq += 1
            conn.execute(
                """INSERT INTO exposure
                   (id, entity_id, ref, description, kind, risk, currency, notional, maturity,
                    is_probable, hedged_pct, status, display_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'open', ?)""",
                (exp_id, entity_ids[row["entity"]], row["ref"], row["description"], row["kind"],
                 row["risk"], row["currency"], str(row["amount"]), row["maturity"].isoformat(),
                 row["is_probable"], payload),
            )
            created += 1

    batch_id = batches.record(conn, "exposure", user,
                              {"created": created, "updated": updated},
                              deletes, restores)
    add_audit(conn, user["name"], "导入敞口", "EXPOSURE",
              f"新增 {created}，更新 {updated}，共 {len(rows)} 行，批次 {batch_id}")
    conn.commit()
    return {"created": created, "updated": updated, "total": len(rows), "batchId": batch_id}


VALUATION_HEADER = ["关系编号", "估值日", "工具公允价值变动", "被套期项目现值变动", "即期要素", "估值来源"]


def valuation_template_csv() -> str:
    return ",".join(VALUATION_HEADER) + "\n"


def parse_valuation_csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValueError("估值文件为空或缺少表头")
    fields = [f.strip() for f in reader.fieldnames]
    missing = [h for h in VALUATION_HEADER if h not in fields]
    if missing:
        raise ValueError("缺少列：" + "、".join(missing))

    rows, errors = [], []
    for line_no, raw in enumerate(reader, start=2):
        if not any((v or "").strip() for v in raw.values()):
            continue

        def get(key):
            return (raw.get(key) or "").strip()

        relation_id = get("关系编号")
        source = get("估值来源")
        if not relation_id:
            errors.append(f"第 {line_no} 行缺少关系编号")
            continue
        if not source:
            errors.append(f"第 {line_no} 行缺少估值来源")
            continue

        try:
            as_of = date.fromisoformat(get("估值日"))
            instrument_fv = money(get("工具公允价值变动"))
            hedged_pv = money(get("被套期项目现值变动"))
            spot = money(get("即期要素")) if get("即期要素") else None
        except Exception:
            errors.append(f"第 {line_no} 行日期或金额格式错误")
            continue

        rows.append({
            "relation_id": relation_id,
            "as_of": as_of,
            "instrument_fv": instrument_fv,
            "hedged_pv": hedged_pv,
            "spot": spot,
            "source": source,
        })

    if errors:
        raise ValueError("；".join(errors))
    if not rows:
        raise ValueError("估值文件没有数据行")
    return rows


def import_valuations(conn: sqlite3.Connection, rows: list[dict], user: dict) -> dict:
    from . import batches

    known = {r["id"] for r in conn.execute("SELECT id FROM hedge_relation").fetchall()}
    missing = {r["relation_id"] for r in rows} - known
    if missing:
        raise ValueError("关系不存在：" + "、".join(sorted(missing)))

    created = updated = 0
    restores: list[dict] = []
    deletes: list[dict] = []
    for row in rows:
        existing = conn.execute(
            "SELECT * FROM valuation WHERE relation_id = ? AND as_of = ? AND source = ?",
            (row["relation_id"], row["as_of"].isoformat(), row["source"]),
        ).fetchone()
        vid = f"V-{row['relation_id']}-{row['as_of'].strftime('%Y%m%d')}-{row['source']}"
        conn.execute(
            """INSERT INTO valuation
               (id, relation_id, as_of, instrument_fv, hedged_pv, spot_component, source, is_primary)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)
               ON CONFLICT(relation_id, as_of, source) DO UPDATE SET
                 instrument_fv = excluded.instrument_fv,
                 hedged_pv = excluded.hedged_pv,
                 spot_component = excluded.spot_component""",
            (vid, row["relation_id"], row["as_of"].isoformat(), str(row["instrument_fv"]),
             str(row["hedged_pv"]), str(row["spot"]) if row["spot"] is not None else None, row["source"]),
        )
        if existing:
            restores.append({"table": "valuation", "row": dict(existing)})
            updated += 1
        else:
            deletes.append({"table": "valuation", "id": vid})
            created += 1

    batch_id = batches.record(conn, "valuation", user,
                              {"created": created, "updated": updated},
                              deletes, restores)
    add_audit(conn, user["name"], "导入估值", "VALUATION",
              f"新增 {created}，更新 {updated}，共 {len(rows)} 行，批次 {batch_id}")
    conn.commit()
    return {"created": created, "updated": updated, "total": len(rows), "batchId": batch_id}


def adopt_valuation(conn: sqlite3.Connection, relation_id: str, source: str, as_of: str,
                    user: dict) -> dict:
    row = conn.execute(
        "SELECT * FROM valuation WHERE relation_id = ? AND source = ? AND as_of = ?",
        (relation_id, source, as_of),
    ).fetchone()
    if row is None:
        raise ValueError("找不到该来源和日期的估值")
    conn.execute("UPDATE valuation SET is_primary = 0 WHERE relation_id = ?", (relation_id,))
    conn.execute("UPDATE valuation SET is_primary = 1 WHERE id = ?", (row["id"],))
    add_audit(conn, user["name"], "采用外部估值", relation_id,
              f"来源 {source}，估值日 {as_of}，工具 {row['instrument_fv']}，项目 {row['hedged_pv']}")
    conn.commit()
    return get_relation(conn, relation_id)


def reconcile_valuations(conn: sqlite3.Connection, period: str | None = None,
                         user: dict | None = None) -> dict:
    if period is None:
        meta = db.app_meta(conn, "meta") or {}
        period = (meta.get("asOf") or "")[:7]

    imported = conn.execute(
        """SELECT * FROM valuation
           WHERE is_primary = 0 AND as_of LIKE ?
           ORDER BY relation_id, as_of, source""",
        (f"{period}%",),
    ).fetchall()
    scope = _scope_for(conn, user)
    if scope:
        allowed = {r["id"] for r in conn.execute(
            f"SELECT id FROM hedge_relation WHERE entity_id IN ({','.join('?' for _ in scope)})",
            tuple(sorted(scope)),
        ).fetchall()}
        imported = [item for item in imported if item["relation_id"] in allowed]

    try:
        mkt = market(conn)
    except ValueError:
        mkt = None

    rows = []
    for item in imported:
        relation = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (item["relation_id"],)).fetchone()
        if relation is None:
            continue
        rel = _load_relation(relation)
        system_fv = system_pv = None
        status = "unsupported"
        if mkt is not None:
            try:
                system_fv, system_pv = price_revalue(rel, mkt)
                status = "matched"
            except ValueError:
                status = "unsupported"

        diff_fv = money(Decimal(str(item["instrument_fv"])) - system_fv) if system_fv is not None else None
        diff_pv = money(Decimal(str(item["hedged_pv"])) - system_pv) if system_pv is not None else None
        if diff_fv is not None and (abs(diff_fv) > Decimal("0.01") or abs(diff_pv) > Decimal("0.01")):
            status = "diff"

        rows.append({
            "relation_id": item["relation_id"],
            "as_of": item["as_of"],
            "source": item["source"],
            "imported_fv": float(item["instrument_fv"]),
            "imported_pv": float(item["hedged_pv"]),
            "system_fv": float(system_fv) if system_fv is not None else None,
            "system_pv": float(system_pv) if system_pv is not None else None,
            "diff_fv": float(diff_fv) if diff_fv is not None else None,
            "diff_pv": float(diff_pv) if diff_pv is not None else None,
            "status": status,
        })

    return {
        "period": period,
        "imported": bool(rows),
        "rows": rows,
        "summary": {
            "rows": len(rows),
            "matched": sum(1 for r in rows if r["status"] == "matched"),
            "diff": sum(1 for r in rows if r["status"] == "diff"),
            "unsupported": sum(1 for r in rows if r["status"] == "unsupported"),
        },
        "balanced": bool(rows) and all(r["status"] == "matched" for r in rows),
    }


GL_HEADER = ["期间", "科目编码", "科目名称", "期初余额", "本期借方", "本期贷方", "期末余额"]
GL_ROLES = ["derivative", "oci_cash_flow", "oci_cost", "oci_ni", "pl_ineffective", "pl_fv", "inventory", "pl_reclass"]


def gl_template_csv() -> str:
    return ",".join(GL_HEADER) + "\n"


def parse_gl_csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValueError("总账文件为空或缺少表头")
    fields = [f.strip() for f in reader.fieldnames]
    missing = [h for h in GL_HEADER if h not in fields]
    if missing:
        raise ValueError("缺少列：" + "、".join(missing))

    rows = []
    for line_no, raw in enumerate(reader, start=2):
        if not any((v or "").strip() for v in raw.values()):
            continue
        try:
            rows.append({
                "period": (raw["期间"] or "").strip(),
                "code": (raw["科目编码"] or "").strip(),
                "name": (raw["科目名称"] or "").strip(),
                "opening": money(raw["期初余额"] or 0),
                "debit": money(raw["本期借方"] or 0),
                "credit": money(raw["本期贷方"] or 0),
                "closing": money(raw["期末余额"] or 0),
            })
        except Exception as exc:
            raise ValueError(f"第 {line_no} 行金额格式错误：{exc}") from exc
    if not rows:
        raise ValueError("总账文件没有数据行")
    return rows


def import_gl(conn: sqlite3.Connection, period: str, rows: list[dict], user: dict) -> dict:
    from . import batches

    if not period:
        raise ValueError("缺少期间")
    old_rows = conn.execute("SELECT * FROM gl_balance WHERE period = ?", (period,)).fetchall()
    restores = [{"table": "gl_balance", "row": dict(r)} for r in old_rows]
    conn.execute("DELETE FROM gl_balance WHERE period = ?", (period,))
    for idx, row in enumerate(rows, start=1):
        conn.execute(
            """INSERT INTO gl_balance
               (id, period, account_code, account_name, opening_cents, debit_cents, credit_cents, closing_cents)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (f"GL-{period}-{idx}", period, row["code"], row["name"],
             _cents(row["opening"]), _cents(row["debit"]), _cents(row["credit"]), _cents(row["closing"])),
        )
    deletes = [{"table": "gl_balance", "id": f"GL-{period}-{i}"} for i in range(1, len(rows) + 1)]
    batch_id = batches.record(conn, "gl", user, {"period": period, "rows": len(rows)},
                              deletes, restores)
    add_audit(conn, user["name"], "导入总账", period, f"{len(rows)} 个科目，批次 {batch_id}")
    conn.commit()
    result = reconcile_gl(conn, period)
    result["batchId"] = batch_id
    return result


def _system_balances(conn: sqlite3.Connection, period: str) -> dict[str, dict]:
    rows = conn.execute(
        """SELECT l.account_name, SUM(l.debit) AS debit, SUM(l.credit) AS credit
           FROM journal_entry e JOIN journal_line l ON l.entry_id = e.id
           WHERE e.period = ? AND e.status IN ('reviewed','posted')
           GROUP BY l.account_name""",
        (period,),
    ).fetchall()
    return {r["account_name"]: {"debit": Decimal(str(r["debit"] or 0)), "credit": Decimal(str(r["credit"] or 0))} for r in rows}


def reconcile_gl(conn: sqlite3.Connection, period: str | None = None) -> dict:
    if period is None:
        meta = db.app_meta(conn, "meta") or {}
        period = (meta.get("asOf") or "")[:7]
    gl_rows = conn.execute("SELECT * FROM gl_balance WHERE period = ?", (period,)).fetchall()
    imported = bool(gl_rows)
    system = _system_balances(conn, period)
    accounts = load_accounts()

    gl_by_name = {r["account_name"]: r for r in gl_rows}
    gl_by_code = {r["account_code"]: r for r in gl_rows if r["account_code"]}
    rows = []
    for role in GL_ROLES:
        acc = accounts[role]
        movement = system.get(acc.name)
        if movement is None and not any(
            r["account_name"] == acc.name or (acc.code and r["account_code"] == acc.code) for r in gl_rows
        ):
            continue

        gl = None
        if acc.code and acc.code in gl_by_code:
            gl = gl_by_code[acc.code]
        elif acc.name in gl_by_name:
            gl = gl_by_name[acc.name]

        debit = movement["debit"] if movement else Decimal("0")
        credit = movement["credit"] if movement else Decimal("0")
        net = debit - credit

        if gl is None:
            rows.append({
                "role": role, "account": acc.name, "code": acc.code,
                "system_debit": float(debit), "system_credit": float(credit),
                "gl_opening": 0.0, "gl_closing": 0.0,
                "expected_closing": float(net), "diff": None,
                "status": "missing_gl", "code_missing": not bool(acc.code),
            })
            continue

        opening = _yuan(gl["opening_cents"])
        expected = money(opening + net)
        closing = _yuan(gl["closing_cents"])
        diff = money(closing - expected)
        status = "matched" if abs(diff) <= Decimal("0.01") else "diff"
        rows.append({
            "role": role, "account": acc.name, "code": acc.code,
            "system_debit": float(debit), "system_credit": float(credit),
            "gl_opening": float(opening), "gl_closing": float(closing),
            "expected_closing": float(expected), "diff": float(diff),
            "status": status, "code_missing": not bool(acc.code),
        })

    diffs = [r for r in rows if r["status"] in ("diff", "missing_gl")]
    return {
        "period": period,
        "imported": imported,
        "rows": rows,
        "summary": {
            "accounts": len(rows),
            "matched": sum(1 for r in rows if r["status"] == "matched"),
            "diff": sum(1 for r in rows if r["status"] == "diff"),
            "missing": sum(1 for r in rows if r["status"] == "missing_gl"),
        },
        "balanced": imported and not diffs,
    }


def _active_rows(conn: sqlite3.Connection, entity_ids: set[str] | None = None) -> list[sqlite3.Row]:
    if entity_ids:
        placeholders = ",".join("?" for _ in entity_ids)
        return conn.execute(
            f"""SELECT * FROM hedge_relation
                WHERE status IN ('active','warning','rebalancing')
                  AND entity_id IN ({placeholders}) ORDER BY id""",
            tuple(sorted(entity_ids)),
        ).fetchall()
    return conn.execute(
        "SELECT * FROM hedge_relation WHERE status IN ('active','warning','rebalancing') ORDER BY id"
    ).fetchall()


WEAK_RATINGS = {"BBB", "BB", "B", "CCC", "CC", "C", "D"}


def inbox(conn: sqlite3.Connection, user: dict) -> dict:
    meta = db.app_meta(conn, "meta") or {}
    period = (meta.get("asOf") or "")[:7]
    role = user["role"]
    scope = _scope_for(conn, user)
    active = _active_rows(conn, scope)
    items = []

    def add(kind, code, relation_id, title, detail):
        items.append({
            "id": f"{kind}-{relation_id}-{code}",
            "kind": kind,
            "code": code,
            "relationId": relation_id,
            "title": title,
            "detail": detail,
        })

    if role in ("reviewer", "admin"):
        for row in active:
            if row["doc_status"] != "reviewed":
                add("review", "document", row["id"], "文档待复核", "指定备忘录未复核")
            entries = conn.execute(
                "SELECT status FROM journal_entry WHERE relation_id = ? AND period = ? AND entry_type = 'period'",
                (row["id"], period),
            ).fetchall()
            if any(e["status"] == "draft" for e in entries):
                add("review", "entries", row["id"], "凭证待复核", "本期凭证仍是草稿")
        for row in conn.execute("SELECT * FROM hedge_relation WHERE status = 'pending' ORDER BY id").fetchall():
            add("review", "relation", row["id"], "关系待审批", "新建关系等待复核")

    if role in ("accountant", "admin"):
        for row in active:
            test = conn.execute(
                "SELECT 1 FROM effectiveness_test WHERE relation_id = ? AND test_date >= ? LIMIT 1",
                (row["id"], f"{period}-01"),
            ).fetchone()
            if test is None:
                add("data", "test", row["id"], "本期未测试", "缺少有效性测试")
            entries = conn.execute(
                "SELECT 1 FROM journal_entry WHERE relation_id = ? AND period = ? AND entry_type = 'period'",
                (row["id"], period),
            ).fetchone()
            if entries is None:
                add("data", "entries", row["id"], "缺少凭证", "本期尚未生成凭证")
            if row["type"] == "cash_flow" and not conn.execute(
                "SELECT 1 FROM reserve_ledger WHERE relation_id = ? AND period = ?", (row["id"], period)
            ).fetchone():
                add("data", "reserve", row["id"], "缺少台账", "现金流量套期未写储备台账")

    return {
        "role": role,
        "period": period,
        "items": items,
        "summary": {
            "total": len(items),
            "review": sum(1 for i in items if i["kind"] == "review"),
            "data": sum(1 for i in items if i["kind"] == "data"),
        },
    }


def relation_memory(conn: sqlite3.Connection, relation_id: str) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)

    logs = conn.execute(
        """SELECT created_at, actor, action, detail FROM audit_log
           WHERE object_id = ? ORDER BY created_at DESC, id DESC LIMIT 20""",
        (relation_id,),
    ).fetchall()
    events = [
        {"at": log["created_at"], "actor": log["actor"], "action": log["action"], "detail": log["detail"] or ""}
        for log in logs
    ]

    stats = {
        "version": row["version"],
        "approvals": conn.execute("SELECT COUNT(*) FROM approval WHERE object_id = ?", (relation_id,)).fetchone()[0],
        "tests": conn.execute("SELECT COUNT(*) FROM effectiveness_test WHERE relation_id = ?", (relation_id,)).fetchone()[0],
        "entries": conn.execute("SELECT COUNT(*) FROM journal_entry WHERE relation_id = ?", (relation_id,)).fetchone()[0],
    }
    last = events[0]["action"] if events else None
    return {"relationId": relation_id, "stats": stats, "lastAction": last, "events": events}


def _diagnose(conn, row, rel, val, m, eff) -> dict:
    period = _period_of(val)
    start = f"{period}-01"
    causes = []

    recommendation_map = {
        "ratio": "rebalance", "offset": "rebalance_or_terminate", "ineffective": "rebalance",
        "expired": "terminate", "expiry": "terminate", "credit": "terminate",
        "document": "review_document", "test": "run_test", "market": "refresh_market",
    }

    def add(code, label, severity, detail, action):
        causes.append({"code": code, "label": label, "severity": severity,
                       "detail": detail, "action": action,
                       "recommendation": recommendation_map.get(code, "review")})

    if not (rel.rebalancing_floor <= rel.ratio <= rel.rebalancing_cap):
        add("ratio", "套期比率失衡", "high",
            f"比率 {rel.ratio}，内控区间 {rel.rebalancing_floor}–{rel.rebalancing_cap}",
            "再平衡：补足或缩减套期工具")

    if eff.offset < Decimal("0.80"):
        add("offset", "抵销比率偏低", "medium",
            f"抵销比率 {eff.offset:.2%}，低于 80% 监控线",
            "检查基差、期限和数量匹配")

    base = abs(m.instrument_pnl) or Decimal("1")
    ineffective_ratio = abs(m.ineffective_pnl) / base
    if abs(m.ineffective_pnl) > Decimal("50000") or ineffective_ratio > Decimal("0.05"):
        add("ineffective", "无效部分偏大", "medium",
            f"本期无效部分 {m.ineffective_pnl:,.2f}，占工具变动 {ineffective_ratio:.2%}",
            "分析无效来源，评估再平衡或终止")

    if row["doc_status"] != "reviewed":
        add("document", "指定备忘录待复核", "medium",
            "文档状态不是已复核", "由复核人复核文档")

    test = conn.execute(
        "SELECT 1 FROM effectiveness_test WHERE relation_id = ? AND test_date >= ? LIMIT 1",
        (row["id"], start),
    ).fetchone()
    if test is None:
        add("test", "本期未做有效性测试", "medium",
            f"{period} 没有测试记录", "运行有效性测试")

    days = (rel.instrument.end - val.as_of).days
    if days < 0:
        add("expired", "工具已过到期日", "high",
            f"到期日 {rel.instrument.end}，估值日 {val.as_of}", "确认展期或终止")
    elif days <= 30:
        add("expiry", "工具临近到期", "medium",
            f"距到期还有 {days} 天", "确认收款或付款计划，评估展期")

    if rel.credit_dominant:
        add("credit", "信用风险占主导", "high",
            "对手方信用风险已影响工具价值", "终止套期并评估对手方")
    elif (rel.instrument.credit_rating or "").upper() in WEAK_RATINGS:
        add("credit", "对手方评级偏低", "medium",
            f"对手方评级 {rel.instrument.credit_rating}", "评估对手方信用，必要时更换")

    market = conn.execute("SELECT MAX(as_of) AS as_of FROM market_data").fetchone()
    if market is None or not market["as_of"] or market["as_of"] < start:
        add("market", "行情未更新到本期", "low",
            f"最新行情 {market['as_of'] if market else '无'}", "刷新行情后重估")

    order = {"high": 0, "medium": 1, "low": 2}
    causes.sort(key=lambda c: order.get(c["severity"], 3))
    return {
        "relationId": row["id"],
        "causes": causes,
        "summary": {
            "total": len(causes),
            "high": sum(1 for c in causes if c["severity"] == "high"),
            "medium": sum(1 for c in causes if c["severity"] == "medium"),
            "low": sum(1 for c in causes if c["severity"] == "low"),
        },
    }


def diagnose_relation(conn: sqlite3.Connection, relation_id: str) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    rel = _load_relation(row)
    val = _load_valuation(conn, relation_id)
    m = measure(rel, val)
    eff = assess_effectiveness(rel, val)
    return _diagnose(conn, row, rel, val, m, eff)


def consolidation(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    meta = db.app_meta(conn, "meta") or {}
    period = (meta.get("asOf") or "")[:7]

    scope = _scope_for(conn, user)
    if scope:
        placeholders = ",".join("?" for _ in scope)
        entities = conn.execute(
            f"SELECT id, name FROM entity WHERE id IN ({placeholders}) ORDER BY id", tuple(sorted(scope))
        ).fetchall()
    else:
        entities = conn.execute("SELECT id, name FROM entity ORDER BY id").fetchall()
    agg = {
        e["id"]: {"id": e["id"], "name": e["name"], "relations": 0, "active": 0,
                  "reserve": 0.0, "ineffective": 0.0, "exposureCount": 0, "exposureAmount": 0.0}
        for e in entities
    }

    for row in conn.execute("SELECT * FROM hedge_relation").fetchall():
        item = agg.get(row["entity_id"])
        if item is None:
            continue
        rel = _load_relation(row)
        val = _load_valuation(conn, row["id"])
        m = measure(rel, val)
        item["relations"] += 1
        if row["status"] in ("active", "warning", "rebalancing"):
            item["active"] += 1
        if rel.type.value in ("cash_flow", "net_investment"):
            item["reserve"] += float(reserve_balance(conn, row["id"], period, m.deferred_oci))
        item["ineffective"] += float(m.ineffective_pnl)

    for row in conn.execute(
        "SELECT entity_id, COUNT(*) AS c, COALESCE(SUM(notional), 0) AS s FROM exposure GROUP BY entity_id"
    ).fetchall():
        item = agg.get(row["entity_id"])
        if item:
            item["exposureCount"] = int(row["c"])
            item["exposureAmount"] = float(row["s"])

    result = list(agg.values())
    for item in result:
        item["reserve"] = round(item["reserve"], 2)
        item["ineffective"] = round(item["ineffective"], 2)
    return {
        "period": period,
        "entities": result,
        "summary": {
            "entities": len(result),
            "relations": sum(i["relations"] for i in result),
            "active": sum(i["active"] for i in result),
            "reserve": round(sum(i["reserve"] for i in result), 2),
            "ineffective": round(sum(i["ineffective"] for i in result), 2),
        },
    }


def data_quality(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    meta = db.app_meta(conn, "meta") or {}
    period = (meta.get("asOf") or "")[:7]
    start = f"{period}-01"
    rows = _active_rows(conn, _scope_for(conn, user))
    total = len(rows)

    counts = {"valuation": 0, "effectiveness": 0, "document": 0, "entries": 0, "reserve": 0}
    issues = []
    for row in rows:
        missing = []

        val = conn.execute(
            "SELECT as_of FROM valuation WHERE relation_id = ? AND is_primary = 1 ORDER BY as_of DESC LIMIT 1",
            (row["id"],),
        ).fetchone()
        if val is None or val["as_of"] < start:
            missing.append("估值")
        else:
            counts["valuation"] += 1

        test = conn.execute(
            "SELECT 1 FROM effectiveness_test WHERE relation_id = ? AND test_date >= ? LIMIT 1",
            (row["id"], start),
        ).fetchone()
        if test is None:
            missing.append("有效性测试")
        else:
            counts["effectiveness"] += 1

        if row["doc_status"] != "reviewed":
            missing.append("备忘录")
        else:
            counts["document"] += 1

        entries = conn.execute(
            "SELECT status FROM journal_entry WHERE relation_id = ? AND period = ? AND entry_type = 'period'",
            (row["id"], period),
        ).fetchall()
        if not entries or any(e["status"] == "draft" for e in entries):
            missing.append("凭证")
        else:
            counts["entries"] += 1

        if row["type"] == "cash_flow" and not conn.execute(
            "SELECT 1 FROM reserve_ledger WHERE relation_id = ? AND period = ?", (row["id"], period)
        ).fetchone():
            missing.append("储备台账")
        else:
            counts["reserve"] += 1

        if missing:
            issues.append({"relationId": row["id"], "name": row["name"], "missing": missing})

    def metric(code, label, done, count):
        rate = round(done / count, 4) if count else 1.0
        level = "ok" if rate >= 1 else ("warn" if rate >= 0.8 else "bad")
        return {"code": code, "label": label, "done": done, "total": count, "rate": rate, "level": level}

    market = conn.execute("SELECT MAX(as_of) AS as_of FROM market_data").fetchone()
    market_ok = bool(market and market["as_of"] and market["as_of"] >= start)

    exp_total = conn.execute("SELECT COUNT(*) FROM exposure").fetchone()[0]
    exp_hedged = conn.execute("SELECT COUNT(*) FROM exposure WHERE hedged_pct > 0").fetchone()[0]

    metrics = [
        metric("valuation", "估值覆盖", counts["valuation"], total),
        metric("effectiveness", "测试覆盖", counts["effectiveness"], total),
        metric("document", "文档复核", counts["document"], total),
        metric("entries", "凭证复核", counts["entries"], total),
        metric("reserve", "台账完整", counts["reserve"], total),
        {
            "code": "exposure", "label": "敞口套保", "done": exp_hedged, "total": exp_total,
            "rate": round(exp_hedged / exp_total, 4) if exp_total else 1.0,
            "level": "ok" if exp_total and exp_hedged == exp_total else "warn",
        },
    ]

    return {
        "period": period,
        "metrics": metrics,
        "market": {"as_of": market["as_of"] if market else None, "ok": market_ok},
        "issues": issues,
        "summary": {
            "relations": total,
            "healthy": total - len(issues),
            "issues": len(issues),
        },
    }


def closing_checklist(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    meta = db.app_meta(conn, "meta") or {}
    period = (meta.get("asOf") or "")[:7]
    start = f"{period}-01"
    rows = _active_rows(conn, _scope_for(conn, user))

    # 1 估值
    missing_val, stale_val = [], []
    for row in rows:
        val = conn.execute(
            "SELECT as_of FROM valuation WHERE relation_id = ? ORDER BY as_of DESC LIMIT 1", (row["id"],)
        ).fetchone()
        if val is None:
            missing_val.append(row["id"])
        elif val["as_of"] < start:
            stale_val.append(row["id"])
    checks = [{
        "code": "valuation", "label": "估值数据", "level": "block",
        "passed": not missing_val and not stale_val,
        "detail": "全部关系有本期估值" if not (missing_val or stale_val)
        else f"缺少估值 {len(missing_val)} 个，估值过期 {len(stale_val)} 个",
        "relations": missing_val + stale_val,
    }]

    # 2 有效性测试
    missing_test = [row["id"] for row in rows if not conn.execute(
        "SELECT 1 FROM effectiveness_test WHERE relation_id = ? AND test_date >= ? LIMIT 1",
        (row["id"], start)).fetchone()]
    checks.append({
        "code": "effectiveness", "label": "有效性测试", "level": "block",
        "passed": not missing_test,
        "detail": "全部关系已测试" if not missing_test else f"{len(missing_test)} 个关系本期未测试",
        "relations": missing_test,
    })

    # 3 指定文档
    pending_doc = [row["id"] for row in rows if row["doc_status"] != "reviewed"]
    checks.append({
        "code": "document", "label": "指定备忘录", "level": "block",
        "passed": not pending_doc,
        "detail": "全部已复核" if not pending_doc else f"{len(pending_doc)} 个关系文档待复核",
        "relations": pending_doc,
    })

    # 4 凭证
    missing_entry, draft_entry = [], []
    for row in rows:
        entries = conn.execute(
            "SELECT status FROM journal_entry WHERE relation_id = ? AND period = ? AND entry_type = 'period'",
            (row["id"], period)).fetchall()
        if not entries:
            missing_entry.append(row["id"])
        elif any(e["status"] == "draft" for e in entries):
            draft_entry.append(row["id"])
    checks.append({
        "code": "entries", "label": "会计凭证", "level": "block",
        "passed": not missing_entry and not draft_entry,
        "detail": "全部凭证已复核" if not (missing_entry or draft_entry)
        else f"未生成 {len(missing_entry)} 个，仍是草稿 {len(draft_entry)} 个",
        "relations": missing_entry + draft_entry,
    })

    # 5 储备台账
    ledger_missing = [row["id"] for row in rows if row["type"] == "cash_flow" and not conn.execute(
        "SELECT 1 FROM reserve_ledger WHERE relation_id = ? AND period = ?", (row["id"], period)).fetchone()]
    checks.append({
        "code": "reserve", "label": "储备台账", "level": "block",
        "passed": not ledger_missing,
        "detail": "现金流量套期的台账齐全" if not ledger_missing else f"{len(ledger_missing)} 个关系缺少台账",
        "relations": ledger_missing,
    })

    # 7 总账对账
    gl = reconcile_gl(conn, period)
    if not gl["imported"]:
        checks.append({
            "code": "gl", "label": "总账对账", "level": "warn", "passed": False,
            "detail": "未导入总账，跳过对账", "relations": [],
        })
    else:
        checks.append({
            "code": "gl", "label": "总账对账", "level": "block",
            "passed": gl["balanced"],
            "detail": "全部科目一致" if gl["balanced"]
            else f"{gl['summary']['diff']} 个科目有差异，{gl['summary']['missing']} 个缺少总账",
            "relations": [],
        })

    # 6 行情
    market = conn.execute("SELECT MAX(as_of) AS as_of FROM market_data").fetchone()
    market_ok = bool(market and market["as_of"] and market["as_of"] >= start)
    checks.append({
        "code": "market", "label": "行情数据", "level": "warn",
        "passed": market_ok,
        "detail": f"最新行情 {market['as_of']}" if market_ok else "行情未更新到本期",
        "relations": [],
    })

    close = conn.execute("SELECT * FROM period_close WHERE period = ?", (period,)).fetchone()
    blocked = [c for c in checks if c["level"] == "block" and not c["passed"]]
    warned = [c for c in checks if c["level"] == "warn" and not c["passed"]]

    if close and close["status"] == "closed":
        status = "closed"
    elif blocked:
        status = "blocked"
    else:
        status = "ready"

    return {
        "period": period,
        "status": status,
        "checks": checks,
        "summary": {
            "passed": sum(1 for c in checks if c["passed"]),
            "blocked": len(blocked),
            "warned": len(warned),
            "total": len(checks),
        },
        "closedBy": close["closed_by"] if close else None,
        "closedAt": close["closed_at"] if close else None,
    }


def close_period(conn: sqlite3.Connection, user: dict) -> dict:
    checklist = closing_checklist(conn)
    if checklist["status"] == "closed":
        raise ValueError("本期已关账")
    blocking = [c for c in checklist["checks"] if c["level"] == "block" and not c["passed"]]
    if blocking:
        raise ValueError("存在阻断项：" + "、".join(c["label"] for c in blocking))

    period = checklist["period"]
    conn.execute(
        """INSERT INTO period_close (period, status, closed_by, closed_at)
           VALUES (?, 'closed', ?, ?)
           ON CONFLICT(period) DO UPDATE SET
             status = 'closed', closed_by = excluded.closed_by, closed_at = excluded.closed_at""",
        (period, user["username"], datetime.now().isoformat(timespec="seconds")),
    )
    add_audit(conn, user["name"], "期末关账", period, "六项检查通过")
    conn.commit()
    return closing_checklist(conn)


def review_document(conn: sqlite3.Connection, relation_id: str, user: dict) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["doc_status"] == "reviewed":
        raise ValueError("文档已复核")
    conn.execute(
        "UPDATE hedge_relation SET doc_status = 'reviewed', doc_complete = 1, updated_at = datetime('now') WHERE id = ?",
        (relation_id,),
    )
    add_audit(conn, user["name"], "复核文档", relation_id, "指定备忘录复核通过")
    conn.commit()
    return get_relation(conn, relation_id)


def market(conn: sqlite3.Connection) -> MarketData:
    rows = conn.execute("SELECT kind, key, value, as_of FROM market_data").fetchall()
    if not rows:
        raise ValueError("没有市场数据")
    data = {"as_of": max(r["as_of"] for r in rows), "fx_spot": {}, "fx_forward": {}, "commodity": {}, "rates": {}}
    for row in rows:
        data[row["kind"]][row["key"]] = str(row["value"])
    return MarketData.from_dict(data)


def market_meta(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        "SELECT as_of, source, fetched_at FROM market_data ORDER BY as_of DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return {}
    return {"as_of": row["as_of"], "source": row["source"] or "", "fetched_at": row["fetched_at"] or ""}


def refresh_market(conn: sqlite3.Connection, user: dict) -> dict:
    from . import mode

    if mode.is_standalone():
        raise ValueError("独立运行模式使用本地行情快照，不联网刷新；请到系统设置切换为“联网运行”")
    data = market_feed.update(conn, actor=user["name"])
    return {"market": market_meta(conn), "quotes": data}


def revalue(conn: sqlite3.Connection, relation_id: str, user: dict) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] in ("pending", "terminated"):
        raise ValueError("待复核或已终止的关系不能重估")

    rel = _load_relation(row)
    mkt = market(conn)
    instrument_fv, hedged_pv = price_revalue(rel, mkt)

    conn.execute(
        """UPDATE valuation SET as_of = ?, instrument_fv = ?, hedged_pv = ?
           WHERE relation_id = ? AND is_primary = 1""",
        (mkt.as_of.isoformat(), str(instrument_fv), str(hedged_pv), relation_id),
    )
    add_audit(conn, user["name"], "按市场数据重估", relation_id,
              f"工具 {instrument_fv:,.2f}，被套期项目 {hedged_pv:,.2f}")
    conn.commit()
    return get_relation(conn, relation_id)


def create_net_investment(conn: sqlite3.Connection, payload: dict, user: dict) -> dict:
    entity_id = payload.get("entityId") or "E-001"
    entity = conn.execute("SELECT * FROM entity WHERE id = ?", (entity_id,)).fetchone()
    if entity is None:
        raise ValueError("主体不存在")

    notional = money(payload.get("notional") or 0)
    if notional <= 0:
        raise ValueError("净投资金额必须大于零")
    instrument_notional = money(payload.get("instrumentNotional") or notional)
    currency = (payload.get("currency") or "USD").upper()
    if len(currency) != 3 or not currency.isalpha():
        raise ValueError("币种不合法")

    as_of = (db.app_meta(conn, "meta") or {}).get("asOf", date.today().isoformat())
    end = f"{int(as_of[:4]) + 1}{as_of[4:]}"
    existing = conn.execute("SELECT COUNT(*) FROM hedge_relation WHERE id LIKE 'H-NI-%'").fetchone()[0]
    relation_id = f"H-NI-{existing + 1:03d}"
    instrument_ref = f"NI-FX-{existing + 1:03d}"
    ratio_value = ratio(instrument_notional / notional)

    relation = {
        "id": relation_id,
        "name": payload.get("name") or "境外经营净投资套期",
        "entity": entity["name"],
        "type": "net_investment",
        "hedged": {
            "ref": f"NI-{existing + 1:03d}",
            "description": payload.get("description") or "境外子公司净资产份额",
            "kind": "net_investment",
            "notional": float(notional),
            "currency": currency,
            "maturity": end,
            "risk": "fx",
        },
        "instrument": {
            "ref": instrument_ref,
            "description": "远期结汇合约",
            "kind": "forward",
            "notional": float(instrument_notional),
            "currency": currency,
            "start": as_of,
            "end": end,
            "counterparty": payload.get("counterparty") or "中国银行",
            "credit_rating": "AA+",
            "terms": {
                "direction": "sell",
                "contract_rate": str(payload.get("contractRate") or "7.0000"),
                "inception_spot": str(payload.get("inceptionSpot") or "7.0000"),
                "hedged_direction": "inflow",
            },
        },
        "ratio": float(ratio_value),
        "designated_on": as_of,
        "method": "定性经济关系分析 + 美元抵销法",
        "correlation": 0.98,
    }

    conn.execute(
        """INSERT INTO instrument
           (id, ref, kind, notional, currency, start_date, end_date, counterparty,
            credit_rating, is_derivative, is_written_option, description)
           VALUES (?, ?, 'forward', ?, ?, ?, ?, ?, 'AA+', 1, 0, '远期结汇合约')""",
        (instrument_ref, instrument_ref, str(instrument_notional), currency, as_of, end,
         payload.get("counterparty") or "中国银行"),
    )
    conn.execute(
        """INSERT INTO hedge_relation
           (id, name, entity_id, type, status, instrument_id, ratio, designated_on, method,
            risk, pair, objective, strategy, ineffective_reason, ratio_basis,
            payload_json, display_json, doc_complete, doc_status, version)
           VALUES (?, ?, ?, 'net_investment', 'active', ?, ?, ?, ?, 'fx', ?, ?, ?, ?, ?, ?, ?, 0, 'pending', 1)""",
        (relation_id, relation["name"], entity_id, instrument_ref, str(ratio_value), as_of,
         relation["method"], f"{currency}/CNY",
         "对冲境外经营净投资的汇率风险。", "按净投资金额的一定比例卖出外币远期。",
         "汇率与远期点差变动。", f"工具 {instrument_notional:,.2f} / 净投资 {notional:,.2f}",
         json.dumps(relation, ensure_ascii=False),
         json.dumps({"amountLabel": f"{currency} {notional:,.0f}",
                     "notionalLabel": f"{currency} {instrument_notional:,.0f}",
                     "rate": str(payload.get("contractRate") or "7.0000"),
                     "instrumentKindLabel": "远期", "creditRating": "AA+"}, ensure_ascii=False)),
    )
    conn.execute(
        """INSERT INTO valuation
           (id, relation_id, as_of, instrument_fv, hedged_pv, source, is_primary)
           VALUES (?, ?, ?, 0, 0, '系统快照', 1)""",
        (f"V-{relation_id}", relation_id, as_of),
    )
    add_audit(conn, user["name"], "指定净投资套期", relation_id, f"净投资 {notional:,.2f} {currency}")
    conn.commit()
    return get_relation(conn, relation_id)


def dispose_net_investment(conn: sqlite3.Connection, relation_id: str, portion,
                           user: dict, reason: str = "") -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["type"] != "net_investment":
        raise ValueError("只有境外经营净投资套期支持处置")
    if row["status"] not in ("active", "warning"):
        raise ValueError("关系已终止或不可处置")

    ratio_value = Decimal(str(portion))
    if ratio_value <= 0 or ratio_value > 1:
        raise ValueError("处置比例必须在 0 到 1 之间")

    rel = _load_relation(row)
    val = _load_valuation(conn, relation_id)
    period = _period_of(val)
    if _period_closed(conn, period):
        raise ValueError("本期已关账，不能处置")

    ledger = conn.execute(
        "SELECT * FROM reserve_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
    ).fetchone()
    reserve = _yuan(ledger["closing_cents"]) if ledger else measure(rel, val).deferred_oci
    amount = money(reserve * ratio_value)

    if amount != 0:
        entry = journal_reclassify(
            amount, "pl", val.as_of, accounts=load_accounts(),
            oci_role="oci_ni", summary="处置境外经营，储备转损益",
        )
        count = conn.execute(
            "SELECT COUNT(*) FROM journal_entry WHERE relation_id = ? AND entry_type = 'disposal'",
            (relation_id,),
        ).fetchone()[0]
        eid = f"JE-{relation_id}-{period.replace('-', '')}-D{count + 1}"
        conn.execute(
            """INSERT INTO journal_entry
               (id, relation_id, period, entry_date, no, entry_type, summary, status, version, source_json)
               VALUES (?, ?, ?, ?, ?, 'disposal', ?, 'draft', 1, NULL)""",
            (eid, relation_id, period, val.as_of.isoformat(), f"记-{count + 11:02d}",
             "处置境外经营，储备转损益"),
        )
        for line_no, line in enumerate(entry.lines, start=1):
            conn.execute(
                """INSERT INTO journal_line
                   (id, entry_id, line_no, account_code, account_name, debit, credit)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (f"{eid}-{line_no}", eid, line_no, line.code, line.account,
                 str(line.debit), str(line.credit)),
            )
        additions = _yuan(ledger["additions_cents"]) if ledger else reserve
        reclassified = (_yuan(ledger["reclassified_cents"]) if ledger else Decimal("0")) + amount
        sync_reserve_ledger(conn, relation_id, period, additions, reclassified)

    payload = json.loads(row["payload_json"])
    remaining = Decimal("1") - ratio_value
    display = json.loads(row["display_json"] or "{}")
    if remaining > 0:
        hedged_notional = money(Decimal(str(payload["hedged"]["notional"])) * remaining)
        instrument_notional = money(Decimal(str(payload["instrument"]["notional"])) * remaining)
        payload["hedged"]["notional"] = str(hedged_notional)
        payload["instrument"]["notional"] = str(instrument_notional)
        display["amountLabel"] = _scale_label(
            display.get("amountLabel", ""), hedged_notional, payload["hedged"].get("currency", "CNY"))
        display["notionalLabel"] = _scale_label(
            display.get("notionalLabel", ""), instrument_notional, payload["instrument"].get("currency", "CNY"))

    version = int(row["version"] or 1) + 1
    status = "terminated" if remaining == 0 else row["status"]
    conn.execute(
        """UPDATE hedge_relation
           SET status = ?, version = ?, payload_json = ?, display_json = ?,
               doc_status = 'pending', doc_complete = 0, updated_at = datetime('now')
           WHERE id = ?""",
        (status, version, json.dumps(payload, ensure_ascii=False),
         json.dumps(display, ensure_ascii=False), relation_id),
    )
    conn.execute(
        """INSERT INTO approval (id, object_type, object_id, step, approver, decision, comment)
           VALUES (?, 'hedge_relation', ?, 3, ?, 'approved', ?)""",
        (f"AP-{relation_id}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}", relation_id,
         user["username"], reason or "处置境外经营"),
    )
    add_audit(conn, user["name"], "处置境外经营", relation_id,
              f"比例 {ratio_value}，转出储备 {amount:,.2f}，版本 v{version}")
    conn.commit()
    return get_relation(conn, relation_id)


def update_relation(conn: sqlite3.Connection, relation_id: str, payload: dict, user: dict) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] in ("terminated", "archived"):
        raise ValueError("已终止的关系不能修改，请重新指定新关系")

    val = _load_valuation(conn, relation_id)
    period = _period_of(val)
    if _period_closed(conn, period):
        raise ValueError("本期已关账，不能修改关系")

    entries = conn.execute(
        "SELECT status FROM journal_entry WHERE relation_id = ? AND period = ? AND entry_type = 'period'",
        (relation_id, period),
    ).fetchall()
    if any(e["status"] in ("reviewed", "posted") for e in entries):
        raise ValueError("本期凭证已复核，不能修改关系；请终止后重新指定")

    relation = json.loads(row["payload_json"])
    old_ratio = Decimal(str(row["ratio"]))
    hedged_notional = money(
        payload["hedgedNotional"] if payload.get("hedgedNotional") is not None else relation["hedged"]["notional"])
    instrument_notional = money(
        payload["instrumentNotional"] if payload.get("instrumentNotional") is not None
        else relation["instrument"]["notional"])
    if hedged_notional <= 0 or instrument_notional <= 0:
        raise ValueError("被套期项目和工具的名义金额必须大于零")

    end_date = payload.get("endDate") or relation["instrument"]["end"]
    try:
        end = _date_of(end_date)
        start = _date_of(relation["instrument"]["start"])
    except Exception as exc:
        raise ValueError("到期日格式错误") from exc
    if end <= start:
        raise ValueError("到期日必须晚于起始日")

    counterparty = payload.get("counterparty") or relation["instrument"]["counterparty"]
    new_ratio = ratio(instrument_notional / hedged_notional)

    relation["hedged"]["notional"] = str(hedged_notional)
    relation["instrument"]["notional"] = str(instrument_notional)
    relation["instrument"]["end"] = end.isoformat()
    relation["instrument"]["counterparty"] = counterparty
    relation["ratio"] = float(new_ratio)

    terms = relation["instrument"].setdefault("terms", {})
    if payload.get("amortRate") not in (None, ""):
        terms["amort_rate"] = str(payload["amortRate"])
    if payload.get("amortMonths") not in (None, ""):
        terms["amort_months"] = str(payload["amortMonths"])

    display = json.loads(row["display_json"] or "{}")
    display["amountLabel"] = _scale_label(
        display.get("amountLabel", ""), hedged_notional, relation["hedged"].get("currency", "CNY"))
    display["notionalLabel"] = _scale_label(
        display.get("notionalLabel", ""), instrument_notional, relation["instrument"].get("currency", "CNY"))
    display["creditRating"] = display.get("creditRating", "AA+")

    version = int(row["version"] or 1) + 1
    conn.execute(
        """UPDATE hedge_relation
           SET ratio = ?, version = ?, payload_json = ?, display_json = ?,
               doc_status = 'pending', doc_complete = 0, updated_at = datetime('now')
           WHERE id = ?""",
        (str(new_ratio), version, json.dumps(relation, ensure_ascii=False),
         json.dumps(display, ensure_ascii=False), relation_id),
    )
    conn.execute(
        """UPDATE instrument SET notional = ?, end_date = ?, counterparty = ? WHERE id = ?""",
        (str(instrument_notional), end.isoformat(), counterparty, relation["instrument"]["ref"]),
    )
    conn.execute(
        """INSERT INTO approval (id, object_type, object_id, step, approver, decision, comment)
           VALUES (?, 'hedge_relation', ?, 1, ?, 'approved', ?)""",
        (f"AP-{relation_id}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}", relation_id,
         user["username"], payload.get("reason") or "修改关系"),
    )
    add_audit(conn, user["name"], "修改关系", relation_id,
              f"比率 {old_ratio} → {new_ratio}，工具 {instrument_notional:,.2f}，版本 v{version}")
    conn.commit()
    return get_relation(conn, relation_id)


def rebalance(conn: sqlite3.Connection, relation_id: str, side: str, new_notional,
              user: dict, reason: str = "") -> dict:
    if side not in ("instrument", "hedged"):
        raise ValueError("side 只能是 instrument 或 hedged")
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] not in ("active", "warning"):
        raise ValueError("只有生效中的关系可以再平衡")

    val = _load_valuation(conn, relation_id)
    period = _period_of(val)
    if _period_closed(conn, period):
        raise ValueError("本期已关账，不能再平衡")

    notional = money(new_notional)
    if notional <= 0:
        raise ValueError("新的名义金额必须大于零")

    payload = json.loads(row["payload_json"])
    display = json.loads(row["display_json"] or "{}")
    if side == "instrument":
        payload["instrument"]["notional"] = str(notional)
        display["notionalLabel"] = f"{notional:,.0f} {payload['instrument']['currency']}"
    else:
        payload["hedged"]["notional"] = str(notional)

    new_ratio = ratio(Decimal(str(payload["instrument"]["notional"])) / Decimal(str(payload["hedged"]["notional"])))
    payload["ratio"] = str(new_ratio)

    rel = _load_relation(row)
    m = measure(rel, val)
    version = int(row["version"] or 1) + 1

    conn.execute(
        """UPDATE hedge_relation
           SET payload_json = ?, display_json = ?, ratio = ?, version = ?,
               doc_status = 'pending', doc_complete = 0, updated_at = datetime('now')
           WHERE id = ?""",
        (json.dumps(payload, ensure_ascii=False), json.dumps(display, ensure_ascii=False),
         str(new_ratio), version, relation_id),
    )
    conn.execute(
        """INSERT INTO approval (id, object_type, object_id, step, approver, decision, comment)
           VALUES (?, 'hedge_relation', ?, 2, ?, 'approved', ?)""",
        (f"AP-{relation_id}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}", relation_id,
         user["username"], reason or "再平衡"),
    )
    add_audit(conn, user["name"], "套期再平衡", relation_id,
              f"{side} 调整为 {notional:,.2f}，比率 {new_ratio}，调整前无效部分 {m.ineffective_pnl:,.2f}，版本 v{version}")
    conn.commit()
    return get_relation(conn, relation_id)


def terminate(conn: sqlite3.Connection, relation_id: str, treatment: str,
              user: dict, reason: str = "", portion=1, forecast_probable=None) -> dict:
    if treatment not in ("retain", "release"):
        raise ValueError("treatment 只能是 retain 或 release")
    if forecast_probable is True and treatment == "release":
        raise ValueError("预期交易仍很可能发生，储备应保留，不能转损益")
    if forecast_probable is False and treatment == "retain":
        raise ValueError("预期交易不再发生，储备应转损益，不能保留")
    try:
        portion_value = Decimal(str(portion))
    except Exception as exc:
        raise ValueError("终止比例必须是数字") from exc
    if portion_value <= 0 or portion_value > 1:
        raise ValueError("终止比例必须在 0 到 1 之间")

    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] not in ("active", "warning"):
        raise ValueError("只有生效中的关系可以终止")

    rel = _load_relation(row)
    val = _load_valuation(conn, relation_id)
    period = _period_of(val)
    if _period_closed(conn, period):
        raise ValueError("本期已关账，不能终止")

    ledger = conn.execute(
        "SELECT * FROM reserve_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
    ).fetchone()
    reserve = _yuan(ledger["closing_cents"]) if ledger else measure(rel, val).deferred_oci
    amount = money(reserve * portion_value)
    partial = portion_value < Decimal("1")

    if treatment == "release" and amount != 0:
        entry = journal_reclassify(amount, "pl", val.as_of, accounts=load_accounts())
        count = conn.execute(
            "SELECT COUNT(*) FROM journal_entry WHERE relation_id = ? AND period = ? AND entry_type = 'terminate'",
            (relation_id, period),
        ).fetchone()[0]
        eid = f"JE-{relation_id}-{period.replace('-', '')}-T{count + 1}"
        conn.execute(
            """INSERT INTO journal_entry
               (id, relation_id, period, entry_date, no, entry_type, summary, status, version, source_json)
               VALUES (?, ?, ?, ?, ?, 'terminate', ?, 'draft', 1, NULL)""",
            (eid, relation_id, period, val.as_of.isoformat(), f"记-{count + 9:02d}",
             "部分终止套期，储备按比例转损益" if partial else "终止套期，储备转损益"),
        )
        for line_no, line in enumerate(entry.lines, start=1):
            conn.execute(
                """INSERT INTO journal_line
                   (id, entry_id, line_no, account_code, account_name, debit, credit)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (f"{eid}-{line_no}", eid, line_no, line.code, line.account,
                 str(line.debit), str(line.credit)),
            )
        additions = _yuan(ledger["additions_cents"]) if ledger else reserve
        reclassified = (_yuan(ledger["reclassified_cents"]) if ledger else Decimal("0")) + amount
        sync_reserve_ledger(conn, relation_id, period, additions, reclassified)

    version = int(row["version"] or 1) + 1
    remaining = Decimal("1") - portion_value
    if remaining > 0:
        payload = json.loads(row["payload_json"])
        hedged_notional = money(Decimal(str(payload["hedged"]["notional"])) * remaining)
        instrument_notional = money(Decimal(str(payload["instrument"]["notional"])) * remaining)
        payload["hedged"]["notional"] = str(hedged_notional)
        payload["instrument"]["notional"] = str(instrument_notional)
        display = json.loads(row["display_json"] or "{}")
        display["amountLabel"] = _scale_label(
            display.get("amountLabel", ""), hedged_notional, payload["hedged"].get("currency", "CNY"))
        display["notionalLabel"] = _scale_label(
            display.get("notionalLabel", ""), instrument_notional, payload["instrument"].get("currency", "CNY"))
        conn.execute(
            """UPDATE hedge_relation
               SET status = ?, version = ?, payload_json = ?, display_json = ?,
                   doc_status = 'pending', doc_complete = 0, updated_at = datetime('now')
               WHERE id = ?""",
            (row["status"], version, json.dumps(payload, ensure_ascii=False),
             json.dumps(display, ensure_ascii=False), relation_id),
        )
    else:
        conn.execute(
            """UPDATE hedge_relation
               SET status = 'terminated', version = ?, doc_status = 'pending', doc_complete = 0,
                   updated_at = datetime('now')
               WHERE id = ?""",
            (version, relation_id),
        )

    conn.execute(
        """INSERT INTO approval (id, object_type, object_id, step, approver, decision, comment)
           VALUES (?, 'hedge_relation', ?, 2, ?, 'approved', ?)""",
        (f"AP-{relation_id}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}", relation_id,
         user["username"], reason or ("部分终止" if partial else "终止套期")),
    )
    add_audit(conn, user["name"], "部分终止套期" if partial else "终止套期", relation_id,
              f"比例 {portion_value}，储备处理 {treatment}，释放 {amount:,.2f}，版本 v{version}")
    conn.commit()
    return get_relation(conn, relation_id)




ROLES = ("accountant", "reviewer", "auditor", "admin")


def _audit_admin(conn, actor: dict, action: str, object_type: str, object_id: str, detail: str) -> None:
    from . import audit

    audit.append(conn, actor["name"], action, object_type, object_id, detail)


def list_users(conn: sqlite3.Connection) -> list[dict]:
    from . import auth

    return [
        {
            "id": row["id"], "username": row["username"], "name": row["name"],
            "role": row["role"], "active": bool(row["active"]),
            "entityIds": auth.entity_ids(conn, row["id"]),
        }
        for row in conn.execute("SELECT * FROM app_user ORDER BY id").fetchall()
    ]


def create_user_admin(conn: sqlite3.Connection, payload: dict, actor: dict) -> dict:
    from . import auth

    username = (payload.get("username") or "").strip()
    name = (payload.get("name") or "").strip()
    role = payload.get("role") or "accountant"
    password = payload.get("password") or ""
    if not username or not name:
        raise ValueError("用户名和姓名不能为空")
    if role not in ROLES:
        raise ValueError("角色不合法")
    if len(password) < 8:
        raise ValueError("密码至少 8 位")
    if conn.execute("SELECT 1 FROM app_user WHERE username = ?", (username,)).fetchone():
        raise ValueError("用户名已存在")

    entity_ids = payload.get("entityIds") or []
    known = {r["id"] for r in conn.execute("SELECT id FROM entity").fetchall()}
    if set(entity_ids) - known:
        raise ValueError("主体不存在")

    rows = conn.execute("SELECT id FROM app_user WHERE id LIKE 'U-%'").fetchall()
    seq = max([int(r["id"].split("-")[-1]) for r in rows] + [0]) + 1
    user_id = f"U-{seq:03d}"
    auth.create_user(conn, user_id, username, name, role, password, entity_ids)
    _audit_admin(conn, actor, "新增用户", "user", user_id, f"{username} / {role}")
    conn.commit()
    return {"id": user_id, "username": username, "name": name, "role": role,
            "active": True, "entityIds": entity_ids}


def reset_user_password(conn: sqlite3.Connection, user_id: str, password: str, actor: dict) -> None:
    from . import auth

    if conn.execute("SELECT 1 FROM app_user WHERE id = ?", (user_id,)).fetchone() is None:
        raise KeyError(user_id)
    auth.set_password(conn, user_id, password)
    _audit_admin(conn, actor, "重置密码", "user", user_id, "密码已重置，旧会话失效")
    conn.commit()


def set_user_active(conn: sqlite3.Connection, user_id: str, active: bool, actor: dict) -> None:
    from . import auth

    row = conn.execute("SELECT * FROM app_user WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise KeyError(user_id)
    if not active:
        if row["id"] == actor["id"]:
            raise ValueError("不能停用当前登录账号")
        if row["role"] == "admin":
            admins = conn.execute(
                "SELECT COUNT(*) FROM app_user WHERE role = 'admin' AND active = 1"
            ).fetchone()[0]
            if admins <= 1:
                raise ValueError("至少保留一个启用的管理员")
    auth.set_active(conn, user_id, active)
    _audit_admin(conn, actor, "启用用户" if active else "停用用户", "user", user_id, row["username"])
    conn.commit()


def set_user_entities(conn: sqlite3.Connection, user_id: str, entity_ids: list[str], actor: dict) -> None:
    from . import auth

    if conn.execute("SELECT 1 FROM app_user WHERE id = ?", (user_id,)).fetchone() is None:
        raise KeyError(user_id)
    known = {r["id"] for r in conn.execute("SELECT id FROM entity").fetchall()}
    if set(entity_ids) - known:
        raise ValueError("主体不存在")
    auth.set_entities(conn, user_id, entity_ids)
    _audit_admin(conn, actor, "设置数据范围", "user", user_id, "、".join(entity_ids) or "全部")
    conn.commit()


def list_entities(conn: sqlite3.Connection) -> list[dict]:
    return [
        {"id": row["id"], "name": row["name"], "currency": row["functional_currency"]}
        for row in conn.execute("SELECT * FROM entity ORDER BY id").fetchall()
    ]


def create_entity(conn: sqlite3.Connection, payload: dict, actor: dict) -> dict:
    name = (payload.get("name") or "").strip()
    currency = (payload.get("currency") or "CNY").strip().upper()
    if not name:
        raise ValueError("主体名称不能为空")
    if len(currency) != 3 or not currency.isalpha():
        raise ValueError("功能货币必须是三位字母代码")
    rows = conn.execute("SELECT id FROM entity WHERE id LIKE 'E-%'").fetchall()
    seq = max([int(r["id"].split("-")[-1]) for r in rows] + [0]) + 1
    entity_id = payload.get("id") or f"E-{seq:03d}"
    if conn.execute("SELECT 1 FROM entity WHERE id = ?", (entity_id,)).fetchone():
        raise ValueError("主体编码已存在")
    conn.execute("INSERT INTO entity (id, name, functional_currency) VALUES (?, ?, ?)",
                 (entity_id, name, currency))
    _audit_admin(conn, actor, "新增主体", "entity", entity_id, name)
    conn.commit()
    return {"id": entity_id, "name": name, "currency": currency}


WEAK_RATINGS = {"BBB", "BB", "B", "CCC", "CC", "C", "D"}


def inception_gate(conn: sqlite3.Connection, row: sqlite3.Row) -> tuple[list[str], list[str]]:
    """指定与审批前的硬门槛和提示。"""
    rel = _load_relation(row)
    blockers: list[str] = []
    warnings: list[str] = []

    if rel.instrument.is_written_option:
        blockers.append("签出期权不能作为套期工具")
    if rel.hedged.kind.value == "forecast" and not rel.hedged.is_probable:
        blockers.append("预期交易未标记为极可能发生")
    if (rel.instrument.credit_rating or "").upper() in WEAK_RATINGS:
        blockers.append(f"对手方评级 {rel.instrument.credit_rating} 偏低，信用风险可能占主导")
    if rel.correlation is not None and rel.correlation < Decimal("0.8"):
        blockers.append(f"经济关系相关系数 {rel.correlation} 低于 0.80")

    if not (rel.rebalancing_floor <= rel.ratio <= rel.rebalancing_cap):
        warnings.append(f"套期比率 {rel.ratio} 不在内控区间 {rel.rebalancing_floor}–{rel.rebalancing_cap}")

    memo = conn.execute(
        "SELECT 1 FROM attachment WHERE object_id = ? AND category = 'memo' AND is_final = 1 LIMIT 1",
        (row["id"],),
    ).fetchone()
    if memo is None:
        warnings.append("尚未上传签字版指定备忘录")

    val = _load_valuation(conn, row["id"])
    if float(val.instrument_fv) == 0 and float(val.hedged_pv) == 0:
        warnings.append("本期估值为零，审批后需先导入或重估才能出凭证")

    return blockers, warnings


def approve(conn: sqlite3.Connection, relation_id: str, user: dict, decision: str, comment: str = "") -> dict:
    if decision not in ("approved", "rejected"):
        raise ValueError("decision 只能是 approved 或 rejected")
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] != "pending":
        raise ValueError("只有待复核的关系可以审批")

    blockers, warnings = inception_gate(conn, row)
    if decision == "approved" and blockers:
        raise ValueError("指定条件未通过：" + "；".join(blockers))

    approved = decision == "approved"
    conn.execute(
        """UPDATE hedge_relation
           SET status = ?, doc_status = ?, doc_complete = ?, updated_at = datetime('now')
           WHERE id = ?""",
        ("active" if approved else "draft", "reviewed" if approved else "draft",
         1 if approved else 0, relation_id),
    )
    conn.execute(
        """INSERT INTO approval (id, object_type, object_id, step, approver, decision, comment)
           VALUES (?, 'hedge_relation', ?, 1, ?, ?, ?)""",
        (f"AP-{relation_id}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}", relation_id,
         user["username"], decision, comment),
    )
    detail = comment or ("指定备忘录复核通过" if approved else "退回修改")
    if warnings:
        detail += "；提示：" + "；".join(warnings)
    add_audit(conn, user["name"], "审批通过" if approved else "审批驳回", relation_id, detail)
    conn.commit()
    return get_relation(conn, relation_id)


def report(conn: sqlite3.Connection, relation_id: str) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    return build_report(_load_relation(row), _load_valuation(conn, relation_id), accounts=load_accounts())


def audit_log(conn: sqlite3.Connection) -> list[dict]:
    return [
        {"time": r["created_at"], "user": r["actor"], "action": r["action"],
         "target": r["object_id"], "detail": r["detail"] or ""}
        for r in conn.execute("SELECT * FROM audit_log ORDER BY created_at DESC, id DESC").fetchall()
    ]
