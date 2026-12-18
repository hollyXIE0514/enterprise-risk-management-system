"""完整演示数据：在基础种子之上补净投资关系和示例附件。可重复执行。"""

from __future__ import annotations

import base64
import sqlite3

from . import attachments, auth, service

PDF = base64.b64encode(
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\n"
    b"trailer<</Root 1 0 R>>\n%%EOF\n"
).decode()


def _user(conn: sqlite3.Connection) -> dict:
    user = auth.authenticate(conn, "chenke", "demo1234")
    if user is None:
        raise RuntimeError("演示账号不存在，请先用 --reset 初始化")
    return user


def apply(conn: sqlite3.Connection) -> dict:
    user = _user(conn)
    created = {"relation": None, "attachments": 0}

    relation = conn.execute("SELECT id FROM hedge_relation WHERE type = 'net_investment' LIMIT 1").fetchone()
    if relation is None:
        result = service.create_net_investment(conn, {
            "name": "境外子公司净投资套期",
            "notional": 1000000,
            "currency": "USD",
            "contractRate": "7.0000",
            "inceptionSpot": "7.0000",
            "counterparty": "中国银行",
        }, user)
        relation_id = result["id"]
        conn.execute(
            "UPDATE valuation SET instrument_fv = 35000, hedged_pv = -30000 WHERE relation_id = ? AND is_primary = 1",
            (relation_id,),
        )
        conn.commit()
        created["relation"] = relation_id
    else:
        relation_id = relation["id"]

    samples = [
        (relation_id, "境外子公司净资产说明.pdf", "memo"),
        ("H-2026-031", "远期结汇合约.pdf", "contract"),
        ("H-2026-031", "指定备忘录-签字版.pdf", "memo"),
    ]
    for object_id, filename, category in samples:
        exists = conn.execute(
            "SELECT 1 FROM attachment WHERE object_id = ? AND filename = ?", (object_id, filename)
        ).fetchone()
        if exists:
            continue
        attachments.add(conn, "relation", object_id, filename, "application/pdf", PDF, user,
                        category=category, is_final=True)
        created["attachments"] += 1

    return created
