"""套期比率内控区间的版本化政策。

区间仅用于内控预警和再平衡评估，不是 CAS 24 套期有效的法定门槛。
新建关系继承创建当时的区间；首次修改前先把旧关系的默认区间落到关系档案，
避免管理员改设置后追溯改变历史判断。
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from engine.models import ratio

from . import db

POLICY_KEY = "ratioControlPolicy"
DEFAULT_FLOOR = "0.8000"
DEFAULT_CAP = "1.2500"
DEFAULT_REASON = "系统默认：沿用传统 80%–125% 经验区间，不是 CAS 24 法定门槛"


def _default_policy() -> dict:
    return {
        "floor": DEFAULT_FLOOR,
        "cap": DEFAULT_CAP,
        "version": 1,
        "effectiveFrom": None,
        "reason": DEFAULT_REASON,
        "updatedBy": "系统",
        "updatedAt": None,
        "history": [],
        "isDefault": True,
    }


def current_policy(conn) -> dict:
    saved = db.app_meta(conn, POLICY_KEY)
    if not isinstance(saved, dict):
        return _default_policy()
    result = _default_policy()
    result.update(saved)
    result["history"] = list(saved.get("history") or [])
    return result


def _relation_counts(conn) -> tuple[int, int]:
    total = legacy = 0
    for row in conn.execute("SELECT payload_json FROM hedge_relation").fetchall():
        total += 1
        try:
            data = json.loads(row["payload_json"] or "{}")
        except (TypeError, ValueError):
            data = {}
        if not data.get("rebalancing_floor") or not data.get("rebalancing_cap"):
            legacy += 1
    return total, legacy


def policy_view(conn) -> dict:
    result = current_policy(conn)
    result["relationCount"], result["legacyCount"] = _relation_counts(conn)
    return result


def snapshot_relation(conn, relation: dict) -> dict:
    """Stamp a new relation with the current internal-control band."""
    policy = current_policy(conn)
    if not relation.get("rebalancing_floor"):
        relation["rebalancing_floor"] = policy["floor"]
    if not relation.get("rebalancing_cap"):
        relation["rebalancing_cap"] = policy["cap"]
    return relation


def _backfill_legacy(conn, policy: dict) -> int:
    """Freeze the prior band onto old relations before a policy change."""
    changed = 0
    for row in conn.execute("SELECT id, payload_json FROM hedge_relation ORDER BY id").fetchall():
        try:
            data = json.loads(row["payload_json"] or "{}")
        except (TypeError, ValueError):
            continue
        updated = False
        if not data.get("rebalancing_floor"):
            data["rebalancing_floor"] = policy["floor"]
            updated = True
        if not data.get("rebalancing_cap"):
            data["rebalancing_cap"] = policy["cap"]
            updated = True
        if updated:
            conn.execute("UPDATE hedge_relation SET payload_json = ? WHERE id = ?",
                         (json.dumps(data, ensure_ascii=False), row["id"]))
            changed += 1
    return changed


def set_policy(conn, payload: dict, user: dict) -> dict:
    from . import audit

    try:
        floor = ratio(payload.get("floor"))
        cap = ratio(payload.get("cap"))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("内控下限和上限必须是数字") from exc
    if not (Decimal("0") < floor < Decimal("1") < cap):
        raise ValueError("内控区间应满足 0 < 下限 < 1 < 上限")
    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise ValueError("请填写设置依据或修改原因")
    effective_text = str(payload.get("effectiveFrom") or date.today().isoformat())
    try:
        date.fromisoformat(effective_text)
    except ValueError as exc:
        raise ValueError("生效日期格式必须是 YYYY-MM-DD") from exc

    previous = current_policy(conn)
    now = datetime.now().isoformat(timespec="seconds")
    history = list(previous.get("history") or [])
    history.append({
        "version": previous["version"], "floor": previous["floor"], "cap": previous["cap"],
        "effectiveFrom": previous.get("effectiveFrom"), "reason": previous.get("reason") or "",
        "updatedBy": previous.get("updatedBy") or "系统", "updatedAt": previous.get("updatedAt"),
    })
    new = {
        "floor": str(floor), "cap": str(cap), "version": int(previous["version"]) + 1,
        "effectiveFrom": effective_text, "reason": reason,
        "updatedBy": user.get("name") or user.get("username"),
        "updatedAt": now, "history": history[-20:], "isDefault": False,
    }
    try:
        backfilled = _backfill_legacy(conn, previous)
        conn.execute(
            """INSERT INTO app_meta (key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (POLICY_KEY, json.dumps(new, ensure_ascii=False)),
        )
        audit.append(conn, user["name"], "修改套期比率内控区间", "settings", "ratioControlPolicy",
                     f"{previous['floor']}–{previous['cap']} → {floor}–{cap}；"
                     f"生效 {effective_text}；原因：{reason}；旧关系保留原区间")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    result = policy_view(conn)
    result["backfilledRelations"] = backfilled
    return result
