"""审计日志哈希链：每条记录带前一条哈希，任何改动都会破坏后续链路。"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime

GENESIS = "GENESIS"


def _digest(prev: str, row) -> str:
    payload = "|".join([
        prev or GENESIS,
        str(row["id"]),
        str(row["actor"]),
        str(row["action"]),
        str(row["object_type"]),
        str(row["object_id"]),
        str(row["detail"] or ""),
        str(row["created_at"]),
    ])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _last_hash(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return (row["hash"] if row and row["hash"] else GENESIS)


_LAST_STAMP = ""


def _next_stamp(conn: sqlite3.Connection) -> str:
    """生成严格递增且不重复的审计编号（同一微秒内连续写入时自动顺延）。"""
    global _LAST_STAMP
    stamp = datetime.now().strftime("%Y%m%d%H%M%S%f")
    if _LAST_STAMP and stamp <= _LAST_STAMP:
        stamp = str(int(_LAST_STAMP) + 1)
    while conn.execute("SELECT 1 FROM audit_log WHERE id=?", (f"L-{stamp}",)).fetchone():
        stamp = str(int(stamp) + 1)
    _LAST_STAMP = stamp
    return stamp


def append(conn: sqlite3.Connection, actor: str, action: str, object_type: str,
           object_id: str, detail: str = "", created_at: str | None = None) -> str:
    created_at = created_at or datetime.now().strftime("%Y-%m-%d %H:%M")
    entry_id = f"L-{_next_stamp(conn)}"
    if getattr(conn, "is_postgres", False):
        # 多用户并发写审计时串行化，避免哈希链分叉；事务结束时自动释放。
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('haa_audit_chain'))")
    prev = _last_hash(conn)
    row = {
        "id": entry_id, "actor": actor, "action": action, "object_type": object_type,
        "object_id": object_id, "detail": detail, "created_at": created_at,
    }
    digest = _digest(prev, row)
    conn.execute(
        """INSERT INTO audit_log
           (id, actor, action, object_type, object_id, detail, created_at, prev_hash, hash)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (entry_id, actor, action, object_type, object_id, detail, created_at, prev, digest),
    )
    return digest


def rebuild_chain(conn: sqlite3.Connection) -> int:
    rows = conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
    prev = GENESIS
    for row in rows:
        digest = _digest(prev, row)
        conn.execute("UPDATE audit_log SET prev_hash = ?, hash = ? WHERE id = ?", (prev, digest, row["id"]))
        prev = digest
    conn.commit()
    return len(rows)


def ensure_chain(conn: sqlite3.Connection) -> None:
    missing = conn.execute(
        "SELECT COUNT(*) FROM audit_log WHERE hash IS NULL OR prev_hash IS NULL"
    ).fetchone()[0]
    if missing:
        rebuild_chain(conn)


def verify(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
    prev = GENESIS
    for index, row in enumerate(rows, start=1):
        expected_prev = prev
        expected_hash = _digest(expected_prev, row)
        if (row["prev_hash"] or GENESIS) != expected_prev or row["hash"] != expected_hash:
            return {
                "ok": False,
                "total": len(rows),
                "checked": index,
                "brokenAt": row["id"],
                "message": f"第 {index} 条记录哈希不匹配",
            }
        prev = expected_hash
    return {"ok": True, "total": len(rows), "checked": len(rows), "brokenAt": None, "message": "链路完整"}


def main(argv=None) -> int:
    import argparse

    from . import db

    parser = argparse.ArgumentParser(description="审计日志哈希链校验")
    parser.add_argument("--db", default=str(__import__("pathlib").Path(__file__).resolve().parent / "haa.db"))
    args = parser.parse_args(argv)

    conn = db.init(args.db)
    result = verify(conn)
    conn.close()
    print(f"校验结果：{'通过' if result['ok'] else '失败'}，共 {result['total']} 条，检查 {result['checked']} 条")
    if not result["ok"]:
        print(f"断裂位置：{result['brokenAt']}，{result['message']}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
