"""视频演示起始数据：苏州澜川主体和基础参数，不含敞口和关系。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from . import auth, db

SEED = Path(__file__).resolve().parent / "seed_meta.json"
ENTITY_NAME = "苏州澜川新能源科技有限公司"
PERIOD = "2026-12"
AS_OF = "2026-12-31"


def apply(conn: sqlite3.Connection) -> dict:
    meta = db.app_meta(conn, "meta") or {}
    meta.update({"entity": ENTITY_NAME, "period": "2026 年 12 月", "asOf": AS_OF,
                 "preparer": "陈可", "reviewer": "王敏"})
    conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES ('meta', ?)",
                 (json.dumps(meta, ensure_ascii=False),))
    conn.execute("UPDATE entity SET name = ?, functional_currency = 'CNY' WHERE id = 'E-001'", (ENTITY_NAME,))

    auth.create_user(conn, "U-002", "chenke", "陈可", "accountant", "demo1234", ["E-001"])
    auth.create_user(conn, "U-003", "wangmin", "王敏", "reviewer", "demo1234", ["E-001"])
    auth.create_user(conn, "U-004", "auditor", "审计", "auditor", "demo1234", ["E-001"])
    auth.set_password(conn, "U-001", "demo1234")

    seed = json.loads(SEED.read_text(encoding="utf-8"))
    for item in seed["disclosure"]:
        is_text = item["type"] == "text"
        conn.execute(
            """INSERT OR REPLACE INTO disclosure_item
               (id, period, code, label, standard, value_text, value_num, source, checked)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (item["code"], PERIOD, item["code"], item["item"], item["standard"],
             item["value"] if is_text else None, None if is_text else item["value"],
             item["source"], item["checked"]),
        )
    for code, text_value, num_value, source in (
        ("D-01", "苏州澜川以锁定欧元出口收汇为目标，使用远期结汇对汇率风险进行套期，不进行投机交易。", None, "关系档案"),
        ("D-02", None, 11730000, "H-2026-051"),
        ("D-03", None, 0, "本期无利率套期"),
        ("D-04", None, 0, "本期无商品套期"),
        ("D-08", None, 25000, "结转表"),
        ("D-09", "对手方为中国工商银行，评级 AA+，未发生违约或评级下调。", None, "对手方主数据"),
    ):
        conn.execute(
            """UPDATE disclosure_item SET value_text = ?, value_num = ?, source = ?
               WHERE code = ? AND period = ?""",
            (text_value, num_value, source, code, PERIOD),
        )

    market = seed["market"]
    for kind in ("fx_spot", "fx_forward", "commodity", "rates"):
        for key, value in market.get(kind, {}).items():
            conn.execute(
                """INSERT OR REPLACE INTO market_data (kind, key, value, as_of, source)
                   VALUES (?, ?, ?, ?, ?)""",
                (kind, key, value, market["as_of"], "演示快照"),
            )
    conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES ('trend', ?)",
                 (json.dumps([0, 0, 0, 0, 25000, 50000], ensure_ascii=False),))
    conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES ('trendLabels', ?)",
                 (json.dumps(["7月", "8月", "9月", "10月", "11月", "12月"], ensure_ascii=False),))
    conn.commit()
    return {"entity": ENTITY_NAME, "period": PERIOD}
