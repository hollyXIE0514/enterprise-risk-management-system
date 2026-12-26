"""任务层：把工具编排成可执行任务。目前只有月末关账。"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from . import db, service, tools
from .reporting import reporting_window


def _record(conn: sqlite3.Connection, task: str, period: str, mode: str, status: str, payload: dict) -> None:
    conn.execute(
        """INSERT INTO task_run (id, task, period, mode, status, summary_json)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (f"TR-{datetime.now().strftime('%Y%m%d%H%M%S%f')}", task, period, mode, status,
         json.dumps(payload, ensure_ascii=False)),
    )
    conn.commit()


def last_run(conn: sqlite3.Connection) -> dict | None:
    row = conn.execute(
        "SELECT * FROM task_run ORDER BY created_at DESC, id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    data = json.loads(row["summary_json"])
    data["createdAt"] = row["created_at"]
    return data


def month_end(conn: sqlite3.Connection, user: dict, dry_run: bool = False) -> dict:
    window = reporting_window(conn)
    period = window["period"]
    start_month = window["startMonth"]
    end_month = window["endMonth"]
    steps: list[dict] = []
    generated: list[dict] = []

    quality = tools.execute(conn, "get_data_quality", {}, user)["result"]
    steps.append({
        "step": "检查数据质量",
        "tool": "get_data_quality",
        "status": "ok",
        "detail": f"{quality['summary']['issues']} 个关系有待补事项",
    })

    rows = conn.execute(
        "SELECT * FROM hedge_relation WHERE status IN ('active','warning') ORDER BY id"
    ).fetchall()

    for row in rows:
        val = conn.execute(
            "SELECT as_of FROM valuation WHERE relation_id = ? AND is_primary = 1 ORDER BY as_of DESC LIMIT 1",
            (row["id"],),
        ).fetchone()
        val_as_of = str(val["as_of"]) if val is not None else ""
        if not val_as_of or not (window["start"] <= val_as_of <= window["end"]):
            steps.append({
                "step": f"生成凭证 {row['id']}",
                "tool": "generate_entries",
                "status": "skipped",
                "detail": f"主估值日 {val_as_of or '缺失'} 不在报告区间",
            })
            continue
        entries = conn.execute(
            "SELECT status FROM journal_entry WHERE relation_id = ? AND entry_date BETWEEN ? AND ? AND entry_type = 'period'",
            (row["id"], window["start"], window["end"]),
        ).fetchall()
        if entries:
            steps.append({
                "step": f"生成凭证 {row['id']}",
                "tool": "generate_entries",
                "status": "skipped",
                "detail": f"本期已有凭证（{entries[0]['status']}）",
            })
            continue
        if service._period_closed(conn, val_as_of[:7]):
            steps.append({
                "step": f"生成凭证 {row['id']}",
                "tool": "generate_entries",
                "status": "skipped",
                "detail": f"{val_as_of[:7]} 期间已关账",
            })
            continue

        if dry_run:
            steps.append({
                "step": f"生成凭证 {row['id']}",
                "tool": "generate_entries",
                "status": "planned",
                "detail": "试运行，不写入",
            })
            continue

        try:
            result = service.generate_entries(conn, row["id"], user, commit=False)
            conn.commit()
            generated.append({"relationId": row["id"], "version": result["entriesMeta"]["version"]})
            steps.append({
                "step": f"生成凭证 {row['id']}",
                "tool": "generate_entries",
                "status": "ok",
                "detail": f"草稿 v{result['entriesMeta']['version']}",
            })
        except Exception as exc:  # 单步失败不影响其他关系
            conn.rollback()
            steps.append({
                "step": f"生成凭证 {row['id']}",
                "tool": "generate_entries",
                "status": "failed",
                "detail": str(exc),
            })

    checklist = service.closing_checklist(conn, user)
    blockers = [
        {"code": c["code"], "label": c["label"], "relations": c["relations"], "detail": c["detail"]}
        for c in checklist["checks"] if c["level"] == "block" and not c["passed"]
    ]
    status = "blocked" if blockers else "ready"

    payload = {
        "task": "month_end",
        "period": period,
        "periodLabel": window["label"],
        "mode": "dry_run" if dry_run else "run",
        "status": status,
        "steps": steps,
        "generated": generated,
        "blockers": blockers,
        "summary": {
            "relations": len(rows),
            "generated": len(generated),
            "blockers": len(blockers),
        },
    }
    _record(conn, "month_end", period, payload["mode"], status, payload)
    return payload
