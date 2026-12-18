"""导入批次与回滚：记录导入前的行快照，撤销时恢复或删除。"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from decimal import Decimal

ALLOWED = {"exposure", "instrument", "valuation", "gl_balance", "hedge_relation", "bundle_link", "attachment"}


def _json_default(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.decode("latin-1")
    return str(value)


def record(conn: sqlite3.Connection, kind: str, user: dict, summary: dict,
           deletes: list[dict], restores: list[dict]) -> str:
    batch_id = f"IMP-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    conn.execute(
        """INSERT INTO import_batch (id, kind, created_by, status, summary_json, undo_json)
           VALUES (?, ?, ?, 'active', ?, ?)""",
        (batch_id, kind, user["name"], json.dumps(summary, ensure_ascii=False, default=_json_default),
         json.dumps({"deletes": deletes, "restores": restores}, ensure_ascii=False, default=_json_default)),
    )
    return batch_id


def list_batches(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM import_batch ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)
    ).fetchall()
    return [
        {
            "id": row["id"], "kind": row["kind"], "createdBy": row["created_by"],
            "createdAt": row["created_at"], "status": row["status"],
            "summary": json.loads(row["summary_json"] or "{}"),
        }
        for row in rows
    ]


def rollback(conn: sqlite3.Connection, batch_id: str, user: dict) -> dict:
    from . import audit

    row = conn.execute("SELECT * FROM import_batch WHERE id = ?", (batch_id,)).fetchone()
    if row is None:
        raise KeyError(batch_id)
    if row["status"] != "active":
        raise ValueError("该批次已撤销")

    undo = json.loads(row["undo_json"] or "{}")
    conn.execute("PRAGMA defer_foreign_keys = ON")
    deleted = restored = 0
    for item in undo.get("deletes", []):
        table = item.get("table")
        if table not in ALLOWED:
            continue
        if table == "hedge_relation":
            has_entries = conn.execute(
                "SELECT 1 FROM journal_entry WHERE relation_id = ? LIMIT 1", (item["id"],)
            ).fetchone()
            has_approval = conn.execute(
                "SELECT 1 FROM approval WHERE object_id = ? LIMIT 1", (item["id"],)
            ).fetchone()
            if has_entries or has_approval:
                raise ValueError(f"关系 {item['id']} 已有凭证或审批，不能整批撤销")
        key = item.get("key", "id")
        conn.execute(f"DELETE FROM {table} WHERE {key} = ?", (item["id"],))
        deleted += 1
    for item in undo.get("restores", []):
        table = item.get("table")
        if table not in ALLOWED:
            continue
        values = item["row"]
        columns = list(values.keys())
        placeholders = ",".join("?" for _ in columns)
        conn.execute(
            f"INSERT OR REPLACE INTO {table} ({','.join(columns)}) VALUES ({placeholders})",
            tuple(values[c] for c in columns),
        )
        restored += 1

    conn.execute("UPDATE import_batch SET status = 'rolled_back' WHERE id = ?", (batch_id,))
    audit.append(conn, user["name"], "撤销导入批次", "batch", batch_id,
                 f"删除 {deleted} 行，恢复 {restored} 行")
    conn.commit()
    return {"id": batch_id, "deleted": deleted, "restored": restored}
