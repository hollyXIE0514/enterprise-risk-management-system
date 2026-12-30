"""预置 HAA 披露项目模板。

HAA 的披露页读取 ``disclosure_item`` 表。任务账簿由仿真数据库复制而来时，
这张表通常没有初始行；在数据库初始化阶段补入 9 条模板，避免进入披露包后
出现空白。D-05、D-06、D-07 在 ``service._disclosure`` 中会按当前关系覆盖。
"""

from __future__ import annotations

import json
import sqlite3


LABELS = [
    ("D-01", "套期策略与风险管理目标", "CAS 37 第五十七条第（一）项、第五十八条", "text"),
    ("D-02", "套期工具名义金额（外汇）", "CAS 37 第六十六条第（四）项", "money"),
    ("D-03", "套期工具名义金额（利率）", "CAS 37 第六十六条第（四）项", "money"),
    ("D-04", "套期工具名义金额（商品）", "CAS 37 第六十六条第（四）项", "money"),
    ("D-05", "套期工具期末公允价值", "CAS 37 第六十六条第（一）项", "money"),
    ("D-06", "现金流量套期储备期末余额", "CAS 37 第六十五条第（二）项", "money"),
    ("D-07", "本期计入损益的套期无效部分（净额）", "CAS 37 第六十七条第（一）项、第六十八条第（二）项", "money"),
    ("D-08", "本期从储备转入损益的金额", "CAS 37 第六十八条第（四）项", "money"),
    ("D-09", "套期工具信用风险", "CAS 37 第七十六、七十七条、第八十八条", "text"),
]
STANDARDS = {code: standard for code, _label, standard, _kind in LABELS}


def _period(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT value FROM app_meta WHERE key = 'meta'").fetchone()
    if not row:
        return ""
    try:
        meta = json.loads(row[0] if not isinstance(row, sqlite3.Row) else row["value"])
    except (TypeError, ValueError):
        return ""
    return str(meta.get("asOf") or "")[:7]


def _relation_snapshot(conn: sqlite3.Connection) -> dict:
    rows = conn.execute(
        "SELECT id, risk, payload_json, display_json FROM hedge_relation "
        "WHERE status != 'terminated' ORDER BY id"
    ).fetchall()
    grouped: dict[str, list[str]] = {"fx": [], "interest_rate": [], "commodity": []}
    amounts = {"fx": 0.0, "interest_rate": 0.0, "commodity": 0.0}
    commodity_labels: list[str] = []
    counterparties: set[str] = set()
    ratings: set[str] = set()
    for row in rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, ValueError):
            payload = {}
        risk = row["risk"] or (payload.get("hedged") or {}).get("risk") or ""
        if risk not in grouped:
            continue
        grouped[risk].append(row["id"])
        instrument = payload.get("instrument") or {}
        try:
            amounts[risk] += float(instrument.get("notional") or 0)
        except (TypeError, ValueError):
            pass
        display = {}
        try:
            display = json.loads(row["display_json"] or "{}")
        except (TypeError, ValueError):
            pass
        if risk == "commodity" and display.get("notionalLabel"):
            commodity_labels.append(str(display["notionalLabel"]))
        if instrument.get("counterparty"):
            counterparties.add(str(instrument["counterparty"]))
        rating = instrument.get("credit_rating") or display.get("creditRating")
        if rating:
            ratings.add(str(rating))
    return {
        "grouped": grouped,
        "amounts": amounts,
        "commodityLabels": commodity_labels,
        "counterparties": counterparties,
        "ratings": ratings,
    }


def _source(ids: list[str], empty: str) -> str:
    return "、".join(ids) if ids else empty


def refresh_citations(conn: sqlite3.Connection) -> None:
    """把旧版披露项目中的错误条款引用更新为校正后的 CAS 37 引用。"""
    for code, standard in STANDARDS.items():
        conn.execute("UPDATE disclosure_item SET standard = ? WHERE code = ? AND standard <> ?", (standard, code, standard))


def seed_disclosure_template(conn: sqlite3.Connection, period: str | None = None) -> int:
    """给一个尚无披露项目的期间插入 9 条模板，返回插入条数。

    幂等：该期间已有 ``disclosure_item`` 时直接返回 0，不覆盖人工维护的模板。
    """
    period = period or _period(conn)
    if not period:
        return 0
    if not conn.execute("SELECT COUNT(*) FROM hedge_relation").fetchone()[0]:
        return 0
    refresh_citations(conn)
    before = conn.execute(
        "SELECT COUNT(*) FROM disclosure_item WHERE period = ?", (period,)
    ).fetchone()[0]

    data = _relation_snapshot(conn)
    grouped = data["grouped"]
    amounts = data["amounts"]
    commodity_ids = grouped["commodity"]
    commodity_labels = data["commodityLabels"]
    commodity_text = " + ".join(commodity_labels) + "（名义数量）" if commodity_labels else ""
    commodity_is_quantity = bool(commodity_labels)
    strategy = (
        "公司以锁定碳酸锂采购成本和销售价格为目标，使用期权、领口等工具对商品价格风险开展现金流量套期，不以投机为目的。"
        if any("碳酸锂" in row["name"] for row in conn.execute("SELECT name FROM hedge_relation").fetchall())
        else "公司以锁定现金流和存货价值为目标，使用远期、互换与期权对汇率、利率和商品价格风险开展套期，不进行投机交易。"
    )

    counterparties = "、".join(sorted(data["counterparties"])) or "未记录"
    ratings = "、".join(sorted(data["ratings"])) or "未记录"
    credit_text = f"交易对手方为{counterparties}，信用评级为{ratings}；本账套为仿真数据。"

    values = {
        "D-01": (strategy, None, "关系档案", 1),
        "D-02": (None, amounts["fx"], _source(grouped["fx"], "无外汇套期关系"), 1),
        "D-03": (None, amounts["interest_rate"], _source(grouped["interest_rate"], "无利率套期关系"), 1),
        "D-04": (commodity_text or None, None if commodity_is_quantity else amounts["commodity"],
                 _source(commodity_ids, "无商品套期关系"), 1),
        "D-05": (None, 0, "系统按当前关系计算", 1),
        "D-06": (None, 0, "系统按当前关系计算", 1),
        "D-07": (None, 0, "系统按当前关系计算", 1),
        "D-08": (None, 0, "结转表", 1),
        "D-09": (credit_text, None, "对手方主数据", 0),
    }
    for code, label, standard, _kind in LABELS:
        text_value, number_value, source, checked = values[code]
        if code == "D-04" and commodity_is_quantity:
            label = "套期工具名义数量（商品）"
        conn.execute(
            """INSERT OR IGNORE INTO disclosure_item
               (id, period, code, label, standard, value_text, value_num, source, checked)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (f"{period}-{code}", period, code, label, standard, text_value, number_value, source, checked),
        )
    after = conn.execute(
        "SELECT COUNT(*) FROM disclosure_item WHERE period = ?", (period,)
    ).fetchone()[0]
    return after - before
