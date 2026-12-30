"""上游原始包存档：保留收到的 JSON、哈希和状态，便于重放和审计。"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime


def _hash(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def record(conn: sqlite3.Connection, bundle_type: str, payload: dict,
           status: str = "imported", error: str | None = None) -> str:
    bundle_id = payload.get("bundle_id") or f"UB-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    row_id = f"UB-{bundle_id}"
    conn.execute(
        """INSERT INTO upstream_bundle
           (id, task_id, generation_id, producer_node, bundle_type, bundle_id,
            payload_json, payload_hash, status, error)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(bundle_id) DO UPDATE SET
             task_id = excluded.task_id,
             generation_id = excluded.generation_id,
             producer_node = excluded.producer_node,
             payload_json = excluded.payload_json,
             payload_hash = excluded.payload_hash,
             status = excluded.status,
             error = excluded.error,
             imported_at = CURRENT_TIMESTAMP""",
        (row_id, payload.get("task_id", ""), payload.get("generation_id", ""),
         payload.get("producer_node", ""), bundle_type, bundle_id,
         json.dumps(payload, ensure_ascii=False, sort_keys=True),
         _hash(payload), status, error),
    )
    return row_id


def set_status(conn: sqlite3.Connection, bundle_id: str, status: str, error: str | None = None) -> None:
    conn.execute(
        "UPDATE upstream_bundle SET status = ?, error = ?, imported_at = CURRENT_TIMESTAMP WHERE bundle_id = ?",
        (status, error, bundle_id),
    )


def list_for_task(conn: sqlite3.Connection, task_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM upstream_bundle WHERE task_id = ? ORDER BY imported_at, id", (task_id,)
    ).fetchall()
    return [
        {"id": r["id"], "taskId": r["task_id"], "generationId": r["generation_id"],
         "producer": r["producer_node"], "type": r["bundle_type"], "bundleId": r["bundle_id"],
         "status": r["status"], "error": r["error"], "importedAt": r["imported_at"]}
        for r in rows
    ]
