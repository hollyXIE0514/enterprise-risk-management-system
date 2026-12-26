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
    }
