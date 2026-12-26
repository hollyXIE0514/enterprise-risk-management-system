"""存储层：SQLite（本地演示/测试）和 PostgreSQL（正式部署）双支持。

传文件路径用 SQLite；传 postgresql:// 或 postgres:// DSN 用 PostgreSQL。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from urllib.parse import urlparse

from . import audit, auth

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "db" / "schema.sql"
SCHEMA_PG = ROOT / "db" / "schema_pg.sql"
CASES = ROOT / "cases"
SEED = Path(__file__).resolve().parent / "seed_meta.json"

CONCLUSION_CODE = {
    "有效": "effective",
    "需再平衡": "rebalance",
    "应终止": "terminate",
    "已终止": "terminate",
    "指定生效": "effective",
}


def is_postgres_target(target: str | Path) -> bool:
    text = str(target)
    return text.startswith("postgresql://") or text.startswith("postgres://")


def connect(target: str | Path):
    if is_postgres_target(target):
        from .pg import PgConnection

        return PgConnection(str(target))

    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def reset(target: str | Path) -> None:
    """清空数据库。SQLite 删文件；PostgreSQL 重建 public schema。"""
    if is_postgres_target(target):
        conn = connect(target)
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
        conn.commit()
        conn.close()
        return
    path = Path(target)
    if path.exists():
        path.unlink()


def schema_for(conn) -> str:
    return SCHEMA_PG.read_text(encoding="utf-8") if getattr(conn, "is_postgres", False) else SCHEMA.read_text(encoding="utf-8")


def load_cases() -> dict[str, dict]:
    cases = {}
    for file in sorted(CASES.glob("*.json")):
        data = json.loads(file.read_text(encoding="utf-8"))
        cases[data["relation"]["id"]] = data
    return cases


def _migrate_journal(conn) -> None:
    """凭证表结构升级：旧库没有 version 字段时重建，历史数据为空不影响。"""
    if getattr(conn, "is_postgres", False):
        conn.execute("ALTER TABLE journal_entry ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1")
        conn.execute("ALTER TABLE attachment ADD COLUMN IF NOT EXISTS category TEXT NOT NULL DEFAULT 'other'")
        conn.execute("ALTER TABLE attachment ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1")
        conn.execute("ALTER TABLE attachment ADD COLUMN IF NOT EXISTS is_final INTEGER NOT NULL DEFAULT 0")
        conn.execute("ALTER TABLE hedge_relation ADD COLUMN IF NOT EXISTS rule_pack TEXT NOT NULL DEFAULT 'CAS24-2017'")
        conn.execute("ALTER TABLE valuation ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT '系统快照'")
        conn.execute("ALTER TABLE approval ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1")
        conn.execute("ALTER TABLE exposure ADD COLUMN IF NOT EXISTS counterparty_entity_id TEXT REFERENCES entity(id)")
        return

    cols = [row[1] for row in conn.execute("PRAGMA table_info(journal_entry)").fetchall()]
    if cols and "version" not in cols:
        conn.executescript("DROP TABLE IF EXISTS journal_line; DROP TABLE IF EXISTS journal_entry;")
        conn.executescript(schema_for(conn))

    att_cols = [row[1] for row in conn.execute("PRAGMA table_info(attachment)").fetchall()]
    if att_cols and "category" not in att_cols:
        conn.execute("ALTER TABLE attachment ADD COLUMN category TEXT NOT NULL DEFAULT 'other'")
        conn.execute("ALTER TABLE attachment ADD COLUMN version INTEGER NOT NULL DEFAULT 1")
        conn.execute("ALTER TABLE attachment ADD COLUMN is_final INTEGER NOT NULL DEFAULT 0")

    rel_cols = [row[1] for row in conn.execute("PRAGMA table_info(hedge_relation)").fetchall()]
    if rel_cols and "rule_pack" not in rel_cols:
        conn.execute("ALTER TABLE hedge_relation ADD COLUMN rule_pack TEXT NOT NULL DEFAULT 'CAS24-2017'")

    val_cols = [row[1] for row in conn.execute("PRAGMA table_info(valuation)").fetchall()]
    if val_cols and "source" not in val_cols:
        conn.execute("ALTER TABLE valuation RENAME TO valuation_old")
        conn.executescript(schema_for(conn))
        conn.execute(
            """INSERT INTO valuation
               (id, relation_id, as_of, instrument_fv, hedged_pv, spot_component,
                model, curve_version, assumptions_json, source, is_primary)
               SELECT id, relation_id, as_of, instrument_fv, hedged_pv, spot_component,
                      model, curve_version, assumptions_json, '系统快照', 1
               FROM valuation_old"""
        )
        conn.execute("DROP TABLE valuation_old")

    audit_cols = [row[1] for row in conn.execute("PRAGMA table_info(audit_log)").fetchall()]
    if audit_cols and "hash" not in audit_cols:
        conn.execute("ALTER TABLE audit_log ADD COLUMN prev_hash TEXT")
        conn.execute("ALTER TABLE audit_log ADD COLUMN hash TEXT")

    exp_cols = [row[1] for row in conn.execute("PRAGMA table_info(exposure)").fetchall()]
    if exp_cols and "counterparty_entity_id" not in exp_cols:
        conn.execute("ALTER TABLE exposure ADD COLUMN counterparty_entity_id TEXT REFERENCES entity(id)")

    appr_cols = [row[1] for row in conn.execute("PRAGMA table_info(approval)").fetchall()]
    if appr_cols and "version" not in appr_cols:
        conn.execute("ALTER TABLE approval ADD COLUMN version INTEGER NOT NULL DEFAULT 1")

    led = [row[1] for row in conn.execute("PRAGMA table_info(reserve_ledger)").fetchall()]
    if led and "opening_cents" not in led:
        conn.execute("DROP TABLE IF EXISTS reserve_ledger")
        conn.executescript(schema_for(conn))


def init(target: str | Path, demo: bool = True, admin_password: str | None = None):
    conn = connect(target)
    conn.executescript(schema_for(conn))
    _migrate_journal(conn)
    if demo:
        if conn.execute("SELECT COUNT(*) FROM hedge_relation").fetchone()[0] == 0:
            seed(conn)
    else:
        seed_minimal(conn, admin_password)
    from .disclosure_template import seed_disclosure_template
    seed_disclosure_template(conn)
    audit.ensure_chain(conn)
    conn.commit()
    return conn


def seed_minimal(conn: sqlite3.Connection, admin_password: str | None = None) -> None:
    """生产空库：只建管理员、主体和报告期，不灌演示数据。"""
    import calendar
    import secrets
    from datetime import date, datetime

    now = datetime.now()
    last_day = date(now.year, now.month, calendar.monthrange(now.year, now.month)[1])
    defaults = {
        "meta": {
            "entity": "集团本部",
            "period": f"{now.year} 年 {now.month} 月",
            "asOf": last_day.isoformat(),
            "preparer": "",
            "reviewer": "",
        },
        "trend": [],
        "trendLabels": [],
        "relationOrder": [],
    }
    for key, value in defaults.items():
        if app_meta(conn, key) is None:
            conn.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)",
                (key, json.dumps(value, ensure_ascii=False)),
            )

    if conn.execute("SELECT COUNT(*) FROM entity").fetchone()[0] == 0:
        conn.execute(
            "INSERT INTO entity (id, name, functional_currency) VALUES ('E-001', '集团本部', 'CNY')"
        )

    if conn.execute("SELECT COUNT(*) FROM app_user").fetchone()[0] == 0:
        password = admin_password or secrets.token_urlsafe(12)
        auth.create_user(conn, "U-001", "admin", "系统管理员", "admin", password)


def seed(conn: sqlite3.Connection) -> None:
    meta = json.loads(SEED.read_text(encoding="utf-8"))
    cases = load_cases()

    for entity in meta["entities"]:
        conn.execute(
            "INSERT OR IGNORE INTO entity (id, name, functional_currency) VALUES (?, ?, ?)",
            (entity["id"], entity["name"], entity["currency"]),
        )

    for user_id, username, name, role in (
        ("U-001", "chenke", "陈可", "accountant"),
        ("U-002", "wangmin", "王敏", "reviewer"),
        ("U-003", "auditor", "审计", "auditor"),
        ("U-004", "admin", "管理员", "admin"),
    ):
        auth.create_user(conn, user_id, username, name, role, "demo1234")

    for exp in meta["exposures"]:
        conn.execute(
            """INSERT OR REPLACE INTO exposure
               (id, entity_id, ref, description, kind, risk, currency, notional, maturity,
                is_probable, hedged_pct, status, display_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)""",
            (
                exp["id"], exp["entityId"], exp["ref"], exp["desc"], exp["kind"], exp["risk"],
                exp["currency"], exp["amount"], exp["date"], exp["hedgedPct"], exp["status"],
                json.dumps(exp, ensure_ascii=False),
            ),
        )

    for rel_id in meta["relationOrder"]:
        case = cases[rel_id]
        relation = case["relation"]
        rmeta = meta["relations"][rel_id]
        hedged = relation["hedged"]
        instrument = relation["instrument"]

        conn.execute(
            """INSERT OR REPLACE INTO instrument
               (id, ref, kind, notional, currency, start_date, end_date, counterparty,
                credit_rating, is_derivative, is_written_option, description)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                instrument["ref"], instrument["ref"], instrument["kind"], instrument["notional"],
                instrument["currency"], instrument["start"], instrument["end"],
                instrument["counterparty"], instrument.get("credit_rating", "AA"),
                1 if instrument.get("is_derivative", True) else 0,
                1 if instrument.get("is_written_option", False) else 0,
                instrument.get("description", ""),
            ),
        )

        display = {
            "amountLabel": rmeta["amountLabel"],
            "notionalLabel": rmeta["notionalLabel"],
            "rate": rmeta["rate"],
            "instrumentKindLabel": rmeta["instrumentKindLabel"],
            "creditRating": rmeta["creditRating"],
        }
        doc_status = {"已复核": "reviewed", "待复核": "pending", "已归档": "reviewed"}.get(rmeta["docStatus"], "draft")

        conn.execute(
            """INSERT OR REPLACE INTO hedge_relation
               (id, name, entity_id, type, status, exposure_id, instrument_id, ratio,
                designated_on, method, risk, pair, objective, strategy,
                ineffective_reason, ratio_basis, payload_json, display_json,
                doc_complete, doc_status, version)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)""",
            (
                rel_id, relation["name"], rmeta["entityId"], relation["type"], rmeta["status"],
                rmeta.get("exposureId"), instrument["ref"], relation["ratio"],
                relation["designated_on"], relation.get("method", ""),
                hedged["risk"], rmeta["pair"], rmeta["objective"], rmeta["strategy"],
                rmeta["ineffectiveReason"], rmeta["ratioBasis"],
                json.dumps(relation, ensure_ascii=False), json.dumps(display, ensure_ascii=False),
                1 if doc_status == "reviewed" else 0, doc_status,
            ),
        )

        val = case["valuation"]
        conn.execute(
            """INSERT OR REPLACE INTO valuation
               (id, relation_id, as_of, instrument_fv, hedged_pv, spot_component, source, is_primary)
               VALUES (?, ?, ?, ?, ?, ?, '系统快照', 1)""",
            (
                f"V-{rel_id}", rel_id, val["as_of"], val["instrument_fv"],
                val["hedged_pv"], val.get("spot_component"),
            ),
        )

        for idx, test in enumerate(rmeta.get("tests", []), start=1):
            conn.execute(
                """INSERT OR REPLACE INTO effectiveness_test
                   (id, relation_id, test_date, method, economic_ok, credit_ok, ratio_ok,
                    offset_ratio, r2, ineffective, conclusion, label, notes)
                   VALUES (?, ?, ?, ?, 1, 1, 1, ?, ?, 0, ?, ?, NULL)""",
                (
                    f"T-{rel_id}-{idx}", rel_id, test["date"], test["method"],
                    test.get("offset"), test.get("r2"), CONCLUSION_CODE.get(test["conclusion"], "effective"),
                    test["conclusion"],
                ),
            )

    for alert in meta["alerts"]:
        conn.execute(
            """INSERT OR REPLACE INTO alert
               (id, level, relation_id, title, description, meta, action)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                f"A-{alert['relationId']}-{alert['title'][:8]}", alert["level"], alert["relationId"],
                alert["title"], alert["desc"], alert["meta"], alert["action"],
            ),
        )

    for item in meta["disclosure"]:
        is_text = item["type"] == "text"
        conn.execute(
            """INSERT OR REPLACE INTO disclosure_item
               (id, period, code, label, standard, value_text, value_num, source, checked)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                item["code"], meta["meta"]["asOf"][:7], item["code"], item["item"], item["standard"],
                item["value"] if is_text else None,
                None if is_text else item["value"],
                item["source"], item["checked"],
            ),
        )

    market = meta.get("market", {})
    for kind in ("fx_spot", "fx_forward", "commodity", "rates"):
        for key, value in market.get(kind, {}).items():
            conn.execute(
                """INSERT OR REPLACE INTO market_data (kind, key, value, as_of, source) VALUES (?, ?, ?, ?, ?)""",
                (kind, key, value, market.get("as_of", meta["meta"]["asOf"]), "演示快照"),
            )

    for idx, log in enumerate(meta["logs"], start=1):
        conn.execute(
            """INSERT INTO audit_log
               (id, actor, action, object_type, object_id, detail, created_at)
               VALUES (?, ?, ?, 'relation', ?, ?, ?)""",
            (f"L-{idx:03d}", log["user"], log["action"], log["target"], log["detail"], log["time"]),
        )

    for key in ("meta", "trend", "trendLabels", "relationOrder"):
        conn.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)",
            (key, json.dumps(meta[key], ensure_ascii=False)),
        )


def app_meta(conn: sqlite3.Connection, key: str):
    row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else None
