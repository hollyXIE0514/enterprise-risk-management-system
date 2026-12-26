"""HAA 报告期间窗口。

默认仍是一个自然月；如果 ``app_meta.meta`` 带有 ``periodStart`` 和
``periodEnd``，数据质量、期末关账和期间流水线会按这个时间区间检查。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date


def _meta(conn: sqlite3.Connection) -> dict:
    row = conn.execute("SELECT value FROM app_meta WHERE key = 'meta'").fetchone()
    if not row:
        return {}
    value = row[0] if not isinstance(row, sqlite3.Row) else row["value"]
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return {}


def reporting_window(conn: sqlite3.Connection) -> dict:
    """返回当前报告区间。

    period 保留 asOf 所在月份，用于凭证期间等现有的月度字段；
    start/end 是两个 ISO 日期，用于数据和关账检查。
    """
    meta = _meta(conn)
    as_of = str(meta.get("asOf") or "")
    if not as_of:
        return {"period": "", "start": "", "end": "", "label": "", "startMonth": "", "endMonth": ""}
    start = str(meta.get("periodStart") or f"{as_of[:8]}01")
    end = str(meta.get("periodEnd") or as_of)
    # 兼容手工编辑或上游传入的完整时间戳。
    start = start.split("T", 1)[0].split(" ", 1)[0]
    end = end.split("T", 1)[0].split(" ", 1)[0]
    try:
        if date.fromisoformat(start) > date.fromisoformat(end):
            start, end = end, start
    except ValueError:
        start, end = f"{as_of[:8]}01", as_of
    return {
        "period": as_of[:7],
        "start": start,
        "end": end,
        "label": str(meta.get("period") or as_of[:7]),
        "startMonth": start[:7],
        "endMonth": end[:7],
        "confirmed": meta.get("periodConfirmed", True) is not False,
    }


def window_months(window: dict) -> list[str]:
    """列出报告区间覆盖的自然月，顺序为从早到晚。"""
    start = window.get("startMonth") or ""
    end = window.get("endMonth") or ""
    if not start or not end or start > end:
        return []
    year, month = (int(part) for part in start.split("-"))
    end_year, end_month = (int(part) for part in end.split("-"))
    months: list[str] = []
    while (year, month) <= (end_year, end_month):
        months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return months


def is_full_month_window(window: dict) -> bool:
    """关账只允许完整的自然月区间；普通查询可以使用任意日期范围。"""
    from calendar import monthrange

    try:
        start = date.fromisoformat(window["start"])
        end = date.fromisoformat(window["end"])
    except (KeyError, TypeError, ValueError):
        return False
    return start.day == 1 and end.day == monthrange(end.year, end.month)[1]


def _period_label(start: str, end: str) -> str:
    return f"{start} 至 {end}"


def ensure_reporting_period(conn: sqlite3.Connection, hints: dict | None = None) -> bool:
    """任务首次有估值数据时，为没有期间设置的任务账簿推定一个报告区间。

    有显式期间时优先使用；否则取非终止关系主估值的最早/最晚日期。推定结果
    标记 periodConfirmed=False，由管理员在系统设置中确认后再关账。已有
    periodStart/periodEnd 的账簿永不覆盖，保证重开保留人工设置。
    """
    meta = _meta(conn)
    if meta.get("periodStart") and meta.get("periodEnd"):
        return False
    hints = hints or {}
    start = str(hints.get("periodStart") or "")
    end = str(hints.get("periodEnd") or "")
    explicit = bool(start and end)
    if not explicit:
        dates = conn.execute(
            """SELECT MIN(v.as_of) AS lo, MAX(v.as_of) AS hi
               FROM valuation v JOIN hedge_relation h ON h.id = v.relation_id
               WHERE v.is_primary = 1 AND h.status != 'terminated'"""
        ).fetchone()
        if not dates or not dates["lo"] or not dates["hi"]:
            return False
        start, end, explicit = str(dates["lo"]), str(dates["hi"]), False
    try:
        start_day, end_day = date.fromisoformat(start[:10]), date.fromisoformat(end[:10])
    except ValueError:
        return False
    if start_day > end_day:
        start_day, end_day = end_day, start_day
    if not explicit:
        from calendar import monthrange
        # 估值日期决定覆盖月份；默认给管理员一个完整自然月候选，便于确认后关账。
        start_day = start_day.replace(day=1)
        end_day = end_day.replace(day=monthrange(end_day.year, end_day.month)[1])
    meta["periodStart"] = start_day.isoformat()
    meta["periodEnd"] = end_day.isoformat()
    meta["asOf"] = end_day.isoformat()
    meta["period"] = str(hints.get("period") or "") or _period_label(start_day.isoformat(), end_day.isoformat())
    meta["periodConfirmed"] = explicit
    conn.execute(
        """INSERT INTO app_meta (key, value) VALUES ('meta', ?)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
        (json.dumps(meta, ensure_ascii=False),),
    )
    conn.commit()
    return True
