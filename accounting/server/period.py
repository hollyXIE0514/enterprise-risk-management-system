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

    if execute and not getattr(conn, "is_postgres", False):
        if getattr(conn, "in_transaction", False):
            conn.commit()
        conn.execute("BEGIN IMMEDIATE")
    try:
        for row in rows:
            rid = row["id"]
            val = conn.execute(
                "SELECT * FROM valuation WHERE relation_id = ? AND is_primary = 1 ORDER BY as_of DESC LIMIT 1",
                (rid,),
            ).fetchone()
            val_as_of = str(val["as_of"]) if val is not None else ""
            val_dated = bool(val is not None and start <= val_as_of <= end)
            val_ok = val_dated and (float(val["instrument_fv"]) != 0 or float(val["hedged_pv"]) != 0)
            test = conn.execute(
                "SELECT * FROM effectiveness_test WHERE relation_id = ? AND test_date >= ? AND test_date <= ? LIMIT 1",
                (rid, start, end),
            ).fetchone()
            entries = conn.execute(
                "SELECT * FROM journal_entry WHERE relation_id = ? AND entry_date BETWEEN ? AND ? AND entry_type = 'period'",
                (rid, start, end),
            ).fetchall()
            reviewed = bool(entries) and all(e["status"] in ("reviewed", "posted") for e in entries)
            needs_ledger = row["type"] in ("cash_flow", "net_investment")
            ledger = conn.execute(
                "SELECT 1 FROM reserve_ledger r WHERE r.relation_id = ? AND EXISTS ("
                "SELECT 1 FROM journal_entry j WHERE j.relation_id = r.relation_id "
                "AND j.period = r.period AND j.entry_type = 'period' "
                "AND j.entry_date BETWEEN ? AND ?)",
                (rid, start, end),
            ).fetchone() if needs_ledger else True

            if execute:
                if val is None:
                    executed.append({"relationId": rid, "step": "valuation", "status": "skipped",
                                     "message": "没有主估值"})
                elif not val_dated:
                    executed.append({"relationId": rid, "step": "valuation", "status": "skipped",
                                     "message": f"主估值日 {val_as_of} 不在报告区间 {start} 至 {end}"})
                elif not val_ok:
                    executed.append({"relationId": rid, "step": "valuation", "status": "skipped",
                                     "message": "估值为零，未自动处理"})
                elif service._period_closed(conn, val_as_of[:7]):
                    executed.append({"relationId": rid, "step": "period", "status": "skipped",
                                     "message": f"{val_as_of[:7]} 期间已关账"})
                else:
                    # 先检查凭证锁定状态：已复核/已过账不能重算，也不应先补测试。
                    month_entries = conn.execute(
                        "SELECT status FROM journal_entry WHERE relation_id = ? AND period = ? AND entry_type = 'period'",
                        (rid, val_as_of[:7]),
                    ).fetchall()
                    if any(e["status"] in ("reviewed", "posted") for e in month_entries) and not entries:
                        executed.append({"relationId": rid, "step": "entries", "status": "skipped",
                                         "message": "该月凭证已复核或已过账，不能按新日期重算"})
                    else:
                        if test is None:
                            service.run_test(conn, rid, actor=user["name"], commit=False)
                            executed.append({"relationId": rid, "step": "test", "status": "done"})
                            test = conn.execute(
                                "SELECT * FROM effectiveness_test WHERE relation_id = ? AND test_date >= ? AND test_date <= ? LIMIT 1",
                                (rid, start, end),
                            ).fetchone()
                        if not entries:
                            service.generate_entries(conn, rid, user, commit=False)
                            executed.append({"relationId": rid, "step": "entries", "status": "done"})
                            entries = conn.execute(
                                "SELECT * FROM journal_entry WHERE relation_id = ? AND entry_date BETWEEN ? AND ? AND entry_type = 'period'",
                                (rid, start, end),
                            ).fetchall()
                            reviewed = bool(entries) and all(e["status"] in ("reviewed", "posted") for e in entries)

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
        if execute:
            conn.commit()
    except Exception:
        if execute:
            conn.rollback()
        raise

    return {
        "period": period,
        "periodLabel": window["label"],
        "stages": list(stages.values()),
        "relations": details,
        "executed": executed,
        "note": "审批和会计判断仍需人工完成；流水线只补测试和凭证草稿。",
    }
