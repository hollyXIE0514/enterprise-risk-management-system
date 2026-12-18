"""演示场景：宁波海辰虚构出口收汇套期，从建主体到关账前一步。"""

from __future__ import annotations

import base64
import json
import sqlite3
from pathlib import Path

from . import attachments, audit, auth, db, gl_post, service

ROOT = Path(__file__).resolve().parent.parent
SEED = Path(__file__).resolve().parent / "seed_meta.json"

ENTITY_NAME = "宁波海辰精密制造有限公司"
PERIOD = "2026-12"
AS_OF = "2026-12-31"
PDF = base64.b64encode(
    b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
).decode()

EXPOSURE_CSV = (
    "主体,单据号,描述,类型,风险,币种,金额,单位,标的,到期日,是否极可能\n"
    f"{ENTITY_NAME},SO-HC-001,美元出口收款,极可能发生的预期交易,外汇风险,USD,2000000,,USD/CNY,2027-06-30,是\n"
)


def _prepare_basics(conn: sqlite3.Connection) -> dict:
    meta = db.app_meta(conn, "meta") or {}
    meta.update({"entity": ENTITY_NAME, "period": "2026 年 12 月", "asOf": AS_OF,
                 "preparer": "陈可", "reviewer": "王敏"})
    conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES ('meta', ?)",
                 (json.dumps(meta, ensure_ascii=False),))
    conn.execute("UPDATE entity SET name = ?, functional_currency = 'CNY' WHERE id = 'E-001'",
                 (ENTITY_NAME,))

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
        ("D-01", "宁波海辰以锁定美元出口收汇为目标，使用远期结汇对汇率风险进行套期，不进行投机交易。", None, "关系档案"),
        ("D-02", None, 14300000, "H-2026-051"),
        ("D-03", None, 0, "本期无利率套期"),
        ("D-04", None, 0, "本期无商品套期"),
        ("D-08", None, 40000, "结转表"),
        ("D-09", "对手方为中国银行宁波分行，评级 AA+，未发生违约或评级下调。", None, "对手方主数据"),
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
                 (json.dumps([0, 0, 0, 0, 40000, 60000], ensure_ascii=False),))
    conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES ('trendLabels', ?)",
                 (json.dumps(["7月", "8月", "9月", "10月", "11月", "12月"], ensure_ascii=False),))
    conn.commit()
    return auth.authenticate(conn, "chenke", "demo1234"), auth.authenticate(conn, "wangmin", "demo1234")


def apply(conn: sqlite3.Connection) -> dict:
    if conn.execute("SELECT COUNT(*) FROM hedge_relation").fetchone()[0] > 0:
        return {"created": False, "reason": "已有关系，跳过场景初始化"}

    accountant, reviewer = _prepare_basics(conn)

    rows = service.parse_exposure_csv(EXPOSURE_CSV)
    service.import_exposures(conn, rows, accountant)
    exposure = conn.execute("SELECT * FROM exposure WHERE ref = 'SO-HC-001'").fetchone()

    relation = service.create_relation(conn, {
        "exposureId": exposure["id"], "hedgeType": "cash_flow", "type": "远期",
        "notional": 2000000, "rate": "7.1500", "counterparty": "中国银行宁波分行",
    }, "陈可")
    rid = relation["id"]
    service.approve(conn, rid, reviewer, "approved", "虚构场景审批")
    service.import_valuations(conn, service.parse_valuation_csv(
        "关系编号,估值日,工具公允价值变动,被套期项目现值变动,即期要素,估值来源\n"
        f"{rid},{AS_OF},120000,-100000,,对手方估值\n"
    ), accountant)
    service.adopt_valuation(conn, rid, "对手方估值", AS_OF, accountant)
    service.run_test(conn, rid)
    service.generate_entries(conn, rid, accountant)
    service.review_entries(conn, rid, reviewer)

    attachments.add(conn, "relation", rid, "海辰-指定备忘录.pdf", "application/pdf", PDF,
                    accountant, category="memo", is_final=True)
    service.reclassify_reserve(conn, rid, 40000, "pl", accountant)
    service.review_entries(conn, rid, reviewer)

    system = service._system_balances(conn, PERIOD)
    lines = ["期间,科目编码,科目名称,期初余额,本期借方,本期贷方,期末余额"]
    for name, movement in system.items():
        debit = float(movement["debit"])
        credit = float(movement["credit"])
        lines.append(f"{PERIOD},,{name},0,{debit:.2f},{credit:.2f},{debit - credit:.2f}")
    service.import_gl(conn, PERIOD, service.parse_gl_csv("\n".join(lines) + "\n"), accountant)

    batch = gl_post.create_batch(conn, PERIOD, accountant)
    if batch.get("id"):
        gl_post.confirm_batch(conn, batch["id"], accountant)

    checklist = service.closing_checklist(conn, reviewer)
    if checklist["status"] != "ready":
        blocked = [c["label"] for c in checklist["checks"] if c["level"] == "block" and not c["passed"]]
        raise RuntimeError("场景自检未通过：" + "、".join(blocked))

    audit.ensure_chain(conn)
    conn.commit()
    return {"created": True, "relation": rid, "exposure": exposure["id"], "closing": checklist["status"]}
