"""导入前预览：只解析和比对，不写库。"""

from __future__ import annotations

import sqlite3

from . import service


def _result(kind: str, total: int, created: int, updated: int, errors: list[str], sample: list[str]) -> dict:
    return {"kind": kind, "total": total, "created": created, "updated": updated,
            "errors": errors, "sample": sample}


def preview_exposures(conn: sqlite3.Connection, text: str, user: dict | None = None) -> dict:
    rows = service.parse_exposure_csv(text)
    known = {r["name"] for r in conn.execute("SELECT name FROM entity").fetchall()}
    errors = []
    missing = {r["entity"] for r in rows} - known
    if missing:
        errors.append("主体不存在：" + "、".join(sorted(missing)))
    if user:
        scope = service._scope_for(conn, user)
        if scope:
            allowed = {
                r["name"] for r in conn.execute(
                    f"SELECT name FROM entity WHERE id IN ({','.join('?' for _ in scope)})",
                    tuple(sorted(scope)),
                ).fetchall()
            }
            outside = {r["entity"] for r in rows} - allowed
            if outside:
                errors.append("主体不在你的数据范围：" + "、".join(sorted(outside)))
    created = updated = 0
    for row in rows:
        if conn.execute("SELECT 1 FROM exposure WHERE ref = ?", (row["ref"],)).fetchone():
            updated += 1
        else:
            created += 1
    return _result("exposure", len(rows), created, updated, errors,
                   [f"{r['ref']} · {r['description']}" for r in rows[:5]])


def preview_instruments(conn: sqlite3.Connection, text: str) -> dict:
    rows = service.parse_instrument_csv(text)
    created = updated = 0
    for row in rows:
        if conn.execute("SELECT 1 FROM instrument WHERE id = ?", (row["ref"],)).fetchone():
            updated += 1
        else:
            created += 1
    return _result("instrument", len(rows), created, updated, [],
                   [f"{r['ref']} · {r['kind_label']}" for r in rows[:5]])


def preview_valuations(conn: sqlite3.Connection, text: str) -> dict:
    rows = service.parse_valuation_csv(text)
    known = {r["id"] for r in conn.execute("SELECT id FROM hedge_relation").fetchall()}
    missing = {r["relation_id"] for r in rows} - known
    errors = []
    if missing:
        errors.append("关系不存在：" + "、".join(sorted(missing)))
    created = updated = 0
    for row in rows:
        if conn.execute(
            "SELECT 1 FROM valuation WHERE relation_id = ? AND as_of = ? AND source = ?",
            (row["relation_id"], row["as_of"].isoformat(), row["source"]),
        ).fetchone():
            updated += 1
        else:
            created += 1
    return _result("valuation", len(rows), created, updated, errors,
                   [f"{r['relation_id']} · {r['source']}" for r in rows[:5]])


def preview_gl(conn: sqlite3.Connection, text: str, period: str) -> dict:
    rows = service.parse_gl_csv(text)
    existing = conn.execute("SELECT COUNT(*) FROM gl_balance WHERE period = ?", (period,)).fetchone()[0]
    errors = []
    if not period:
        errors.append("缺少期间")
    return _result("gl", len(rows), len(rows), existing, errors,
                   [f"{r['code']} · {r['name']}" for r in rows[:5]])
