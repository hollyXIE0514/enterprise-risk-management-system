"""期末流程状态机：估值 → 测试 → 凭证 → 复核 → 台账。"""

from __future__ import annotations

import sqlite3

from . import service
from .reporting import reporting_window


def _period(conn: sqlite3.Connection) -> str:
    meta = service.db.app_meta(conn, "meta") or {}
    return (meta.get("asOf") or "")[:7]


def pipeline(conn: sqlite3.Connection, user: dict, execute: bool = False) -> dict:
    window = reporting_window(conn)
    period = window["period"]
    start = window["start"]
    end = window["end"]
    start_month = window["startMonth"]
    end_month = window["endMonth"]
    scope = service._scope_for(conn, user)
    rows = service._active_rows(conn, scope)

    stages = {
        "valuation": {"key": "valuation", "label": "估值", "done": 0, "total": len(rows)},
        "test": {"key": "test", "label": "有效性测试", "done": 0, "total": len(rows)},
        "entries": {"key": "entries", "label": "生成凭证", "done": 0, "total": len(rows)},
        "review": {"key": "review", "label": "凭证复核", "done": 0, "total": len(rows)},
        "ledger": {"key": "ledger", "label": "储备台账", "done": 0, "total": 0},
    }
    details = []
    executed = []

    for row in rows:
        rid = row["id"]
        val = conn.execute(
            "SELECT * FROM valuation WHERE relation_id = ? AND is_primary = 1", (rid,)
        ).fetchone()
        val_ok = val is not None and (float(val["instrument_fv"]) != 0 or float(val["hedged_pv"]) != 0)
        test = conn.execute(
            "SELECT * FROM effectiveness_test WHERE relation_id = ? AND test_date >= ? AND test_date <= ? LIMIT 1",
            (rid, start, end),
        ).fetchone()
        entries = conn.execute(
            "SELECT * FROM journal_entry WHERE relation_id = ? AND period BETWEEN ? AND ? AND entry_type = 'period'",
            (rid, start_month, end_month),
        ).fetchall()
        reviewed = bool(entries) and all(e["status"] in ("reviewed", "posted") for e in entries)
        needs_ledger = row["type"] in ("cash_flow", "net_investment")
        ledger = conn.execute(
            "SELECT 1 FROM reserve_ledger WHERE relation_id = ? AND period BETWEEN ? AND ?",
            (rid, start_month, end_month),
        ).fetchone() if needs_ledger else True

        if execute:
            if not val_ok:
                executed.append({"relationId": rid, "step": "valuation", "status": "skipped",
                                 "message": "估值为零，未自动处理"})
            else:
                if test is None:
                    service.run_test(conn, rid)
                    executed.append({"relationId": rid, "step": "test", "status": "done"})
                    test = conn.execute(
                        "SELECT * FROM effectiveness_test WHERE relation_id = ? AND test_date >= ? AND test_date <= ? LIMIT 1",
                        (rid, start, end),
                    ).fetchone()
                if not entries:
                    service.generate_entries(conn, rid, user)
                    executed.append({"relationId": rid, "step": "entries", "status": "done"})
                    entries = conn.execute(
                        "SELECT * FROM journal_entry WHERE relation_id = ? AND period BETWEEN ? AND ? AND entry_type = 'period'",
                        (rid, start_month, end_month),
                    ).fetchall()

        stages["valuation"]["done"] += 1 if val_ok else 0
        stages["test"]["done"] += 1 if test is not None else 0
        stages["entries"]["done"] += 1 if entries else 0
        stages["review"]["done"] += 1 if reviewed else 0
        if needs_ledger:
            stages["ledger"]["total"] += 1
            stages["ledger"]["done"] += 1 if ledger else 0

        details.append({
            "relationId": rid,
            "valuation": val_ok,
            "test": test is not None,
            "entries": bool(entries),
            "reviewed": reviewed,
            "ledger": bool(ledger),
        })

    return {
        "period": period,
        "periodLabel": window["label"],
        "stages": list(stages.values()),
        "relations": details,
        "executed": executed,
        "note": "审批和会计判断仍需人工完成；流水线只补测试和凭证草稿。",
    }
