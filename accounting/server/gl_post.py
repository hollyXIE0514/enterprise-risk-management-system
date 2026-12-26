"""凭证回写总账：生成过账包，支持确认或自动推送。"""

from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
import urllib.error
import urllib.request
from datetime import datetime


def _used_entry_ids(conn: sqlite3.Connection, period: str) -> set[str]:
    used: set[str] = set()
    for row in conn.execute(
        "SELECT entry_ids_json FROM gl_posting_batch WHERE period = ? AND status != 'failed'", (period,)
    ).fetchall():
        used.update(json.loads(row["entry_ids_json"] or "[]"))
    return used


def _payload(conn: sqlite3.Connection, period: str) -> tuple[list[str], list[dict]]:
    used = _used_entry_ids(conn, period)
    entries = conn.execute(
        """SELECT * FROM journal_entry
           WHERE period = ? AND status IN ('reviewed','posted') AND entry_type IN ('period','reclass','terminate','amortization','disposal')
           ORDER BY no""",
        (period,),
    ).fetchall()
    payload, ids = [], []
    for entry in entries:
        if entry["id"] in used or entry["status"] == "posted":
            continue
        lines = conn.execute("SELECT * FROM journal_line WHERE entry_id = ? ORDER BY line_no", (entry["id"],)).fetchall()
        for line in lines:
            payload.append({
                "batch": "", "no": entry["no"], "date": entry["entry_date"],
                "summary": entry["summary"], "code": line["account_code"],
                "account": line["account_name"], "debit": line["debit"], "credit": line["credit"],
            })
        ids.append(entry["id"])
    return ids, payload


def _csv(rows: list[dict], batch_id: str) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["批次", "凭证号", "日期", "摘要", "科目编码", "科目名称", "借方", "贷方"])
    for row in rows:
        writer.writerow([batch_id, row["no"], row["date"], row["summary"], row["code"],
                         row["account"], row["debit"], row["credit"]])
    return buffer.getvalue()


def _push(rows: list[dict], batch_id: str) -> tuple[bool, str]:
    endpoint = os.environ.get("HAA_GL_ENDPOINT", "").strip()
    if not endpoint:
        return False, "未配置总账接口，等待人工确认"
    request = urllib.request.Request(
        endpoint,
        data=json.dumps({"batchId": batch_id, "lines": rows}, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + os.environ.get("HAA_GL_TOKEN", "")},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return 200 <= response.status < 300, response.read().decode("utf-8", "replace")[:500]
    except Exception as exc:
        return False, f"推送失败：{exc}"


def _rows_for_ids(conn: sqlite3.Connection, entry_ids: list[str], batch_id: str) -> list[dict]:
    rows: list[dict] = []
    for entry_id in entry_ids:
        entry = conn.execute("SELECT * FROM journal_entry WHERE id = ?", (entry_id,)).fetchone()
        if entry is None:
            continue
        lines = conn.execute("SELECT * FROM journal_line WHERE entry_id = ? ORDER BY line_no", (entry_id,)).fetchall()
        for line in lines:
            rows.append({
                "batch": batch_id, "no": entry["no"], "date": entry["entry_date"],
                "summary": entry["summary"], "code": line["account_code"],
                "account": line["account_name"], "debit": line["debit"], "credit": line["credit"],
            })
    return rows


def create_batch(conn: sqlite3.Connection, period: str, user: dict) -> dict:
    from . import audit

    ids, rows = _payload(conn, period)
    if not ids:
        raise ValueError("没有可过账的已复核凭证")

    batch_id = f"GLB-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    for row in rows:
        row["batch"] = batch_id
    text = _csv(rows, batch_id)
    ok, response = _push(rows, batch_id)
    status = "posted" if ok else "exported"
    conn.execute(
        """INSERT INTO gl_posting_batch (id, period, entry_ids_json, csv_text, status, response, created_by)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (batch_id, period, json.dumps(ids), text, status, response, user["name"]),
    )
    if ok:
        conn.executemany("UPDATE journal_entry SET status = 'posted' WHERE id = ?", [(i,) for i in ids])
    audit.append(conn, user["name"], "生成总账过账包", "batch", batch_id,
                 f"{len(ids)} 张凭证，{len(rows)} 行，状态 {status}")
    conn.commit()
    return {"id": batch_id, "period": period, "status": status, "entries": len(ids),
            "lines": len(rows), "response": response, "csv": text}


def confirm_batch(conn: sqlite3.Connection, batch_id: str, user: dict) -> dict:
    from . import audit

    row = conn.execute("SELECT * FROM gl_posting_batch WHERE id = ?", (batch_id,)).fetchone()
    if row is None:
        raise KeyError(batch_id)
    if row["status"] != "exported":
        raise ValueError("只有待确认的批次可以确认")
    ids = json.loads(row["entry_ids_json"])
    conn.executemany("UPDATE journal_entry SET status = 'posted' WHERE id = ?", [(i,) for i in ids])
    conn.execute("UPDATE gl_posting_batch SET status = 'posted', response = ? WHERE id = ?",
                 ("人工确认已过账", batch_id))
    audit.append(conn, user["name"], "确认总账过账", "batch", batch_id, f"{len(ids)} 张凭证")
    conn.commit()
    return {"id": batch_id, "status": "posted", "entries": len(ids)}


def fail_batch(conn: sqlite3.Connection, batch_id: str, reason: str, user: dict) -> dict:
    from . import audit

    row = conn.execute("SELECT * FROM gl_posting_batch WHERE id = ?", (batch_id,)).fetchone()
    if row is None:
        raise KeyError(batch_id)
    conn.execute("UPDATE gl_posting_batch SET status = 'failed', response = ? WHERE id = ?",
                 (reason or "总账退回", batch_id))
    audit.append(conn, user["name"], "总账过账退回", "batch", batch_id, reason or "总账退回")
    conn.commit()
    return {"id": batch_id, "status": "failed"}


def retry_batch(conn: sqlite3.Connection, batch_id: str, user: dict) -> dict:
    """重试被总账退回的批次；同一批次号重放，不新建批次。"""
    from . import audit

    row = conn.execute("SELECT * FROM gl_posting_batch WHERE id = ?", (batch_id,)).fetchone()
    if row is None:
        raise KeyError(batch_id)
    if row["status"] != "failed":
        raise ValueError("只有被退回的批次可以重试")
    ids = json.loads(row["entry_ids_json"] or "[]")
    already_posted = conn.execute(
        "SELECT COUNT(*) FROM journal_entry WHERE id IN (%s) AND status = 'posted'" % ",".join("?" for _ in ids),
        ids,
    ).fetchone()[0] if ids else 0
    if already_posted:
        raise ValueError("批次中已有凭证过账，不能整批重试")
    rows = _rows_for_ids(conn, ids, batch_id)
    if not rows:
        raise ValueError("批次没有可重放的分录")
    ok, response = _push(rows, batch_id)
    status = "posted" if ok else "exported"
    conn.execute("UPDATE gl_posting_batch SET status = ?, response = ? WHERE id = ?", (status, response, batch_id))
    if ok:
        conn.executemany("UPDATE journal_entry SET status = 'posted' WHERE id = ?", [(i,) for i in ids])
    audit.append(conn, user["name"], "重试总账过账", "batch", batch_id,
                 f"{len(ids)} 张凭证，状态 {status}")
    conn.commit()
    return {"id": batch_id, "status": status, "entries": len(ids), "lines": len(rows), "response": response}


def list_batches(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM gl_posting_batch ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)
    ).fetchall()
    return [
        {"id": r["id"], "period": r["period"], "status": r["status"], "response": r["response"],
         "createdBy": r["created_by"], "createdAt": r["created_at"],
         "entries": len(json.loads(r["entry_ids_json"] or "[]"))}
        for r in rows
    ]


def get_csv(conn: sqlite3.Connection, batch_id: str) -> tuple[str, str]:
    row = conn.execute("SELECT * FROM gl_posting_batch WHERE id = ?", (batch_id,)).fetchone()
    if row is None:
        raise KeyError(batch_id)
    return f"{batch_id}.csv", row["csv_text"]
