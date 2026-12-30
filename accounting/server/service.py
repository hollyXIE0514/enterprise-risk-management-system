"""服务层：把数据库、计算内核和前端需要的结构拼在一起。

对外只暴露 JSON 友好的 dict，金额转 float，日期转 ISO 字符串。
"""

from __future__ import annotations

import base64
import csv
import io
import json
import re
import sqlite3
from datetime import date, datetime
from decimal import Decimal

from engine import (
    Conclusion,
    HedgeRelation,
    Valuation,
    assess_effectiveness,
    build,
    build_report,
    measure,
)
from engine.journal import reclassify as journal_reclassify
from engine.ledger import amortize
from engine.models import InstrumentKind, ItemKind, JournalLine, RiskType, money, ratio


def _date_of(value) -> date:
    """上游包可能给带时区的完整 ISO 时间串（集成说明承诺"时间戳截成日期"）。

    兼容 `2030-06-30` / `2030-06-30T16:00:00+08:00` / `2030-06-30 16:00:00`。
    """
    text = str(value).replace("t", "T").split("T", 1)[0].split(" ", 1)[0]
    return date.fromisoformat(text)
from engine.pricing import MarketData, revalue as price_revalue
from engine.hedge_cost import fx_spot_component, option_time_value
from engine.scenarios import SCENARIOS as SCENARIO_DEFS, scenario as scenario_def, shock_market

from . import effectiveness_methods, instrument_terms, market_feed, ratio_policy, valuation_models
from .accounts import load_accounts

from . import db
from .reporting import is_full_month_window, reporting_window, window_months

KIND_LABEL = {"forecast": "极可能发生的预期交易", "firm_commitment": "确定承诺",
              "asset": "已确认资产", "liability": "已确认负债", "net_investment": "境外经营净投资"}
RISK_LABEL = {"fx": "外汇风险", "interest_rate": "利率风险", "commodity": "商品价格风险", "credit": "信用风险"}
STATUS_LABEL = {"open": "未套保", "partial": "部分套保", "hedged": "已套保", "closed": "已关闭"}
INSTRUMENT_CODE = {"远期": "forward", "买入期权": "option", "互换": "swap", "期货": "futures"}
INSTRUMENT_KIND_LABEL = {"forward": "远期", "option": "期权", "swap": "互换", "futures": "期货",
                         "non_derivative": "非衍生工具"}
CONCLUSION_LABEL = {"effective": "有效", "rebalance": "需再平衡", "terminate": "应终止"}


def _load_relation(row: sqlite3.Row) -> HedgeRelation:
    return HedgeRelation.from_dict(json.loads(row["payload_json"]))


def _load_valuation(conn: sqlite3.Connection, relation_id: str) -> Valuation:
    row = conn.execute(
        "SELECT * FROM valuation WHERE relation_id = ? AND is_primary = 1 ORDER BY as_of DESC LIMIT 1", (relation_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"关系 {relation_id} 没有估值数据")
    spot = row["spot_component"]
    return Valuation(
        as_of=_date_of(row["as_of"]),
        instrument_fv=money(row["instrument_fv"]),
        hedged_pv=money(row["hedged_pv"]),
        spot_component=money(spot) if spot is not None else None,
    )


def _effectiveness_observations(conn: sqlite3.Connection, relation_id: str) -> list[dict]:
    """每个估值日取一条用于回归的观测；优先当日主估值，否则按来源排序取第一条。"""
    rows = conn.execute(
        "SELECT as_of, instrument_fv, hedged_pv, source, is_primary FROM valuation "
        "WHERE relation_id = ? ORDER BY as_of, is_primary DESC, source", (relation_id,)
    ).fetchall()
    chosen: dict[str, dict] = {}
    for row in rows:
        day = str(row["as_of"])[:10]
        if day not in chosen:
            chosen[day] = {"date": day, "instrument_fv": float(row["instrument_fv"]),
                           "hedged_pv": float(row["hedged_pv"])}
    return list(chosen.values())


def _effectiveness_method_state(conn: sqlite3.Connection, row: sqlite3.Row,
                                rel: HedgeRelation) -> dict:
    payload = json.loads(row["payload_json"] or "{}")
    observations = _effectiveness_observations(conn, row["id"])
    recommendation = effectiveness_methods.recommend(
        rel.instrument.kind.value, rel.hedged.risk.value, len(observations)
    )
    saved = payload.get("effectivenessMethod")
    saved = saved if isinstance(saved, dict) else {}
    chosen = str(saved.get("code") or "")
    if not effectiveness_methods.is_valid(chosen):
        chosen = recommendation["method"]
    return {
        "code": chosen, "label": effectiveness_methods.label(chosen),
        "confirmed": bool(saved.get("confirmed", False)),
        "source": saved.get("source") or "system_recommendation",
        "rationale": str(saved.get("rationale") or recommendation["reason"]),
        "recommended": recommendation["method"],
        "recommendedLabel": recommendation["label"],
        "recommendationReason": recommendation["reason"],
        "observationCount": len(observations), "observations": observations,
    }


def set_effectiveness_method(conn: sqlite3.Connection, relation_id: str,
                             payload: dict, user: dict) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    code = str(payload.get("method") or "").strip()
    if not effectiveness_methods.is_valid(code):
        raise ValueError("请选择有效的定量测算方法")
    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise ValueError("请填写选择或调整方法的依据")
    observations = _effectiveness_observations(conn, relation_id)
    if code == "regression" and len(observations) < effectiveness_methods.MIN_REGRESSION_OBSERVATIONS:
        raise ValueError(
            f"回归分析法至少需要 {effectiveness_methods.MIN_REGRESSION_OBSERVATIONS} 个不同估值日，"
            f"当前只有 {len(observations)} 期")
    try:
        val = _load_valuation(conn, relation_id)
    except ValueError:
        val = None
    if val is not None and _period_closed(conn, _period_of(val)):
        raise ValueError("本期已关账，不能修改有效性评估方法")
    rel = _load_relation(row)
    previous = _effectiveness_method_state(conn, row, rel)
    body = json.loads(row["payload_json"] or "{}")
    body["effectivenessMethod"] = {
        "code": code, "confirmed": True,
        "source": "manual" if code != previous["recommended"] else "confirmed_recommendation",
        "rationale": reason, "updatedBy": user["name"],
        "updatedAt": datetime.now().isoformat(timespec="seconds"),
    }
    conn.execute("UPDATE hedge_relation SET payload_json = ? WHERE id = ?",
                 (json.dumps(body, ensure_ascii=False), relation_id))
    add_audit(conn, user["name"], "选择有效性评估方法", relation_id,
              f"{previous['label']} → {effectiveness_methods.label(code)}；依据：{reason}")
    conn.commit()
    return get_relation(conn, relation_id)


INEFFECTIVE_CAUSE_OPTIONS = [
    ("basis", "基差变化"),
    ("term", "期限不匹配"),
    ("quantity", "数量不匹配"),
    ("spec", "商品规格差异"),
    ("timing", "定价时间差"),
    ("credit", "信用风险"),
    ("valuation", "估值假设变化"),
    ("design", "套期设计问题"),
    ("other", "其他"),
]
INEFFECTIVE_CAUSE_LABELS = dict(INEFFECTIVE_CAUSE_OPTIONS)


def _gain_loss_bridge(rel, measurement) -> dict:
    """Return a checked bridge between instrument and hedged-item changes."""
    is_fair_value = rel.type.value == "fair_value"
    if is_fair_value:
        reconciled = measurement.instrument_pnl + measurement.hedged_pnl == measurement.ineffective_pnl
        components = [
            {"key": "instrument", "label": "套期工具变动", "amount": float(measurement.instrument_pnl),
             "treatment": "计入当期损益"},
            {"key": "hedged", "label": "被套期项目变动", "amount": float(measurement.hedged_pnl),
             "treatment": "调整账面价值并计入当期损益"},
            {"key": "ineffective", "label": "无效部分", "amount": float(measurement.ineffective_pnl),
             "treatment": "计入当期损益"},
        ]
        equation = "套期工具变动 + 被套期项目变动 = 无效部分"
        note = "两者变动方向相反时相互抵销；合计净额是计入当期损益的无效部分。"
    else:
        reconciled = measurement.instrument_pnl == (
            measurement.deferred_oci + measurement.ineffective_pnl + measurement.cost_of_hedging_oci
        )
        components = [
            {"key": "instrument", "label": "套期工具变动", "amount": float(measurement.instrument_pnl),
             "treatment": "工具公允价值变动"},
            {"key": "effective", "label": "有效部分", "amount": float(measurement.deferred_oci),
             "treatment": "计入其他综合收益 / 套期储备"},
            {"key": "ineffective", "label": "无效部分", "amount": float(measurement.ineffective_pnl),
             "treatment": "计入当期损益"},
            {"key": "costOfHedging", "label": "套期成本", "amount": float(measurement.cost_of_hedging_oci),
             "treatment": "按套期成本处理"},
            {"key": "hedged", "label": "被套期项目变动", "amount": float(measurement.hedged_pnl),
             "treatment": "用于有效性评估，不直接计入损益"},
        ]
        equation = "套期工具变动 = 有效部分 + 无效部分 + 套期成本"
        note = ("有效部分先计入其他综合收益中的套期储备，待被套期交易影响损益时转出；"
                "无效部分计入当期损益；被套期项目变动用于评估抵销效果。")
    return {
        "type": rel.type.value,
        "components": components,
        "equation": equation,
        "note": note,
        "reconciled": bool(reconciled),
    }


def _designation_timing(conn: sqlite3.Connection, row: sqlite3.Row, rel) -> dict:
    """Validate designation timing against instrument start and earlier evidence dates."""
    designated_text = str(row["designated_on"] or "")
    blockers: list[str] = []
    warnings: list[str] = []
    try:
        designated = _date_of(designated_text)
    except Exception:
        designated = None
    start = rel.instrument.start
    if designated is None:
        blockers.append("指定日缺失或格式不正确")
    elif designated > start:
        blockers.append(f"指定日 {designated.isoformat()} 晚于套期工具开始日 {start.isoformat()}")

    latest = conn.execute(
        "SELECT MIN(as_of) AS d FROM valuation WHERE relation_id = ?", (row["id"],)
    ).fetchone()
    first_val = str(latest["d"]) if latest and latest["d"] else None
    latest_test = conn.execute(
        "SELECT MIN(test_date) AS d FROM effectiveness_test WHERE relation_id = ?", (row["id"],)
    ).fetchone()
    first_test = str(latest_test["d"]) if latest_test and latest_test["d"] else None
    if designated and first_val and first_val[:10] < designated.isoformat():
        warnings.append(f"最早估值日 {first_val[:10]} 早于指定日 {designated.isoformat()}，请核对指定是否在套期开始时完成")
    if designated and first_test and first_test[:10] < designated.isoformat():
        warnings.append(f"最早有效性测试日 {first_test[:10]} 早于指定日 {designated.isoformat()}，请核对指定时点")

    if blockers:
        status = "late"
    elif warnings:
        status = "warning"
    else:
        status = "ok"
    return {
        "designatedOn": designated_text,
        "instrumentStart": start.isoformat(),
        "earliestValuation": first_val[:10] if first_val else None,
        "earliestTest": first_test[:10] if first_test else None,
        "blockers": blockers,
        "warnings": warnings,
        "status": status,
    }


def _ineffective_key(relation_id: str) -> str:
    return "ineffectiveAnalysis:" + relation_id


def get_ineffective_analysis(conn: sqlite3.Connection, relation_id: str) -> dict:
    value = db.app_meta(conn, _ineffective_key(relation_id)) or {}
    return {
        "causeCodes": list(value.get("causeCodes") or []),
        "note": str(value.get("note") or ""),
        "decision": str(value.get("decision") or ""),
        "evidence": str(value.get("evidence") or ""),
        "updatedBy": value.get("updatedBy"),
        "updatedAt": value.get("updatedAt"),
    }


def set_ineffective_analysis(conn: sqlite3.Connection, relation_id: str, payload: dict, user: dict) -> dict:
    if conn.execute("SELECT 1 FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone() is None:
        raise KeyError(relation_id)
    raw_codes = payload.get("causeCodes") or payload.get("codes") or []
    if not isinstance(raw_codes, list):
        raise ValueError("原因代码必须是列表")
    codes = list(dict.fromkeys(str(code) for code in raw_codes))
    unknown = [code for code in codes if code not in INEFFECTIVE_CAUSE_LABELS]
    if unknown:
        raise ValueError("无效原因不在可选范围：" + "、".join(unknown))
    if not codes:
        raise ValueError("请至少选择一项无效原因")
    note = str(payload.get("note") or "").strip()
    if not note:
        raise ValueError("请填写无效原因分析说明")
    if "other" in codes and len(codes) == 1 and not note:
        raise ValueError("选择“其他”时请详细说明原因")
    decision = str(payload.get("decision") or "").strip()
    if decision not in ("", "continue", "rebalance", "terminate"):
        raise ValueError("处理建议只能是继续、再平衡或终止")
    evidence = str(payload.get("evidence") or "").strip()[:1000]
    record = {
        "causeCodes": codes,
        "note": note[:2000],
        "decision": decision,
        "evidence": evidence,
        "updatedBy": user.get("name") or user.get("username"),
        "updatedAt": datetime.now().isoformat(timespec="seconds"),
    }
    conn.execute(
        """INSERT INTO app_meta (key, value) VALUES (?, ?)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
        (_ineffective_key(relation_id), json.dumps(record, ensure_ascii=False)),
    )
    labels = "、".join(INEFFECTIVE_CAUSE_LABELS[c] for c in codes)
    add_audit(conn, user["name"], "记录无效原因分析", relation_id,
              f"{labels}；处理建议：{decision or '待定'}；{note[:120]}")
    conn.commit()
    return get_ineffective_analysis(conn, relation_id)


def _scale_label(old: str, value, currency: str) -> str:
    text = old or ""
    if re.match(r"^[A-Z]{3}\b", text):
        return f"{currency} {value:,.0f}"
    match = re.search(r"([^\d,.\s]+)\s*$", text)
    if match:
        return f"{value:,.0f} {match.group(1)}"
    return f"{value:,.0f}"


def reserve_schedule(conn: sqlite3.Connection, relation_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM reserve_ledger WHERE relation_id = ? ORDER BY period", (relation_id,)
    ).fetchall()
    return [
        {
            "period": row["period"],
            "opening": float(_yuan(row["opening_cents"])),
            "additions": float(_yuan(row["additions_cents"])),
            "reclassified": float(_yuan(row["reclassified_cents"])),
            "closing": float(_yuan(row["closing_cents"])),
        }
        for row in rows
    ]


def reserve_csv(conn: sqlite3.Connection, relation_id: str) -> str:
    rows = reserve_schedule(conn, relation_id)
    if not rows:
        raise ValueError("该关系暂无储备台账，先生成凭证")
    lines = ["期间,期初余额,本期增加,本期转出,期末余额"]
    for row in rows:
        lines.append(
            f"{row['period']},{row['opening']:.2f},{row['additions']:.2f},"
            f"{row['reclassified']:.2f},{row['closing']:.2f}"
        )
    return "\n".join(lines) + "\n"


def _tests(conn: sqlite3.Connection, relation_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM effectiveness_test WHERE relation_id = ? ORDER BY test_date DESC, rowid DESC",
        (relation_id,),
    ).fetchall()
    return [
        {
            "date": r["test_date"],
            "method": r["method"],
            "offset": float(r["offset_ratio"]) if r["offset_ratio"] is not None else None,
            "r2": float(r["r2"]) if r["r2"] is not None else None,
            "conclusion": r["label"] or CONCLUSION_LABEL.get(r["conclusion"], r["conclusion"]),
        }
        for r in rows
    ]


def _entries(conn: sqlite3.Connection) -> dict:
    return {}


RULE_PACKS = [
    {
        "id": "CAS24-2017",
        "name": "CAS 24（2017）套期会计",
        "effectiveFrom": "2018-01-01",
        "status": "current",
        "notes": ["三分类", "四道门槛", "再平衡", "套期成本", "净敞口仅限外汇"],
    }
]


def list_rule_packs(conn: sqlite3.Connection) -> list[dict]:
    counts = {
        r[0]: r[1]
        for r in conn.execute("SELECT rule_pack, COUNT(*) FROM hedge_relation GROUP BY rule_pack").fetchall()
    }
    return [dict(pack, relations=counts.get(pack["id"], 0)) for pack in RULE_PACKS]


def relation_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    rel = _load_relation(row)
    val = _load_valuation(conn, row["id"])
    display = json.loads(row["display_json"] or "{}")
    valuation_model_row = conn.execute(
        "SELECT model FROM valuation WHERE relation_id = ? AND is_primary = 1 ORDER BY as_of DESC LIMIT 1",
        (row["id"],),
    ).fetchone()
    valuation_model = (valuation_model_row["model"] if valuation_model_row else "") or ""

    m = measure(rel, val)
    eff = assess_effectiveness(rel, val)
    method_state = _effectiveness_method_state(conn, row, rel)
    method_metrics = effectiveness_methods.metrics(
        method_state["code"], val.instrument_fv, val.hedged_pv, method_state["observations"])
    entries, entry_meta = _entry_payload(conn, row, rel, m, val)

    status = row["status"]
    if status == "active" and eff.conclusion is Conclusion.REBALANCE:
        status = "warning"

    payload = json.loads(row["payload_json"])
    period = _period_of(val)
    reserve_value = 0.0
    if rel.type.value in ("cash_flow", "net_investment"):
        reserve_value = float(reserve_balance(conn, row["id"], period, m.deferred_oci))
    return {
        "id": row["id"],
        "gainLossBridge": _gain_loss_bridge(rel, m),
        "designationTiming": _designation_timing(conn, row, rel),
        "ineffectiveAnalysis": get_ineffective_analysis(conn, row["id"]),
        "name": row["name"],
        "entity": dict(conn.execute("SELECT name FROM entity WHERE id = ?", (row["entity_id"],)).fetchone() or {"name": ""})["name"],
        "type": row["type"],
        "typeLabel": {"cash_flow": "现金流量套期", "fair_value": "公允价值套期", "net_investment": "境外经营净投资套期"}[row["type"]],
        "risk": RISK_LABEL.get(row["risk"], row["risk"]),
        "riskCode": row["risk"],
        "valuationDate": val.as_of.isoformat(),
        "pair": row["pair"],
        "status": status,
        "hedged": {
            "desc": payload["hedged"]["description"],
            "ref": payload["hedged"]["ref"],
            "kind": ItemKind(payload["hedged"]["kind"]).label,
            "amountLabel": display.get("amountLabel", ""),
            "amount": float(payload["hedged"]["notional"]),
            "currency": payload["hedged"]["currency"],
            "period": payload["hedged"]["maturity"],
            "account": payload["hedged"].get("account", ""),
        },
        "instrument": {
            "desc": payload["instrument"].get("description", ""),
            "ref": payload["instrument"]["ref"],
            # 历史导入包/上游数据曾把 instrumentKindLabel 存为英文代码；
            # API 统一输出中文，中文自定义标签（如“买入期权”）原样保留。
            "kind": INSTRUMENT_KIND_LABEL.get(
                str(display.get("instrumentKindLabel") or "").strip().lower(),
                display.get("instrumentKindLabel") or rel.instrument.kind.label,
            ),
            "notionalLabel": display.get("notionalLabel", ""),
            "notional": float(payload["instrument"]["notional"]),
            "account": payload["hedged"].get("account", ""),
            "rate": display.get("rate", "") or (payload["instrument"].get("terms") or {}).get("priceSummary", "")
                    or instrument_terms.price_summary(payload["instrument"].get("terms") or {}),
            "start": payload["instrument"]["start"],
            "end": payload["instrument"]["end"],
            "counterparty": payload["instrument"]["counterparty"],
            "creditRating": display.get("creditRating", payload["instrument"].get("credit_rating", "")),
        },
        "ratio": float(row["ratio"]),
        "designatedAt": row["designated_on"],
        "method": method_state["label"],
        "methodNarrative": row["method"],
        "effectivenessMethod": {
            **{k: v for k, v in method_state.items() if k != "observations"},
            "options": effectiveness_methods.options(method_state["observationCount"]),
            "minimumRegressionObservations": effectiveness_methods.MIN_REGRESSION_OBSERVATIONS,
            "metrics": method_metrics,
        },
        "objective": row["objective"] or "",
        "strategy": row["strategy"] or "",
        "ineffectiveReason": row["ineffective_reason"] or "",
        "ratioBasis": row["ratio_basis"] or "",
        "docStatus": {"reviewed": "已复核", "pending": "待复核", "draft": "草稿"}.get(row["doc_status"], "草稿"),
        "approvalPolicy": approval_policy(conn, row["id"]),
        "assessment": {
            "conclusion": eff.conclusion.label,
            "economic": eff.economic, "creditOK": eff.credit_ok, "ratioOK": eff.ratio_ok,
            "method": method_state["code"], "methodLabel": method_state["label"],
            "methodMetrics": method_metrics,
            "floor": str(rel.rebalancing_floor), "cap": str(rel.rebalancing_cap),
            "basis": float(val.spot_component if rel.cost_of_hedging and val.spot_component is not None else val.instrument_fv),
            "notes": list(eff.notes), "measurementNotes": list(m.notes),
        },
        "rulePack": row["rule_pack"] if "rule_pack" in row.keys() else "CAS24-2017",
        "valuation": {
            "instrumentFV": float(val.instrument_fv),
            "hedgedPV": float(val.hedged_pv),
            "effective": float(m.deferred_oci),
            "ineffective": float(m.ineffective_pnl),
            "offset": float(method_metrics["offset"]),
            "r2": method_metrics.get("r2"),
            "slope": method_metrics.get("slope"),
            "sampleSize": method_metrics.get("sampleSize"),
            "model": valuation_model,
            "modelLabel": valuation_models.label(valuation_model),
            "reserve": reserve_value,
        },
        "tests": _tests(conn, row["id"]),
        "diagnosis": _diagnose(conn, row, rel, val, m, eff),
        "memory": relation_memory(conn, row["id"]),
        "attachments": __import__("server.attachments", fromlist=["list_for"]).list_for(
            conn, "relation", row["id"]),
        "amortization": amortization_view(conn, row["id"]),
        "entries": entries,
        "entriesMeta": entry_meta,
        "reserveRoll": reserve_roll(conn, row["id"], period),
    }




def _cents(value) -> int:
    return int((money(value) * 100).to_integral_value())


def _yuan(cents) -> Decimal:
    return (Decimal(int(cents)) / 100).quantize(Decimal("0.01"))


def _period_of(val) -> str:
    return val.as_of.strftime("%Y-%m")


def _prior_closing(conn: sqlite3.Connection, relation_id: str, period: str) -> Decimal:
    row = conn.execute(
        """SELECT closing_cents FROM reserve_ledger
           WHERE relation_id = ? AND period < ? ORDER BY period DESC LIMIT 1""",
        (relation_id, period),
    ).fetchone()
    return _yuan(row["closing_cents"]) if row else Decimal("0.00")


def _prior_hedge_cost_closing(conn: sqlite3.Connection, relation_id: str, period: str):
    row = conn.execute(
        "SELECT closing_cents FROM hedge_cost_ledger WHERE relation_id = ? AND period < ? ORDER BY period DESC LIMIT 1",
        (relation_id, period),
    ).fetchone()
    return _yuan(row["closing_cents"]) if row else Decimal("0.00")


def sync_hedge_cost_ledger(conn: sqlite3.Connection, relation_id: str, period: str,
                           additions, reclassified=None) -> dict:
    opening = _prior_hedge_cost_closing(conn, relation_id, period)
    existing = conn.execute(
        "SELECT * FROM hedge_cost_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
    ).fetchone()
    reclass = _yuan(existing["reclassified_cents"]) if reclassified is None and existing else money(reclassified or 0)
    add = money(additions)
    closing = money(opening + add - reclass)
    rid = existing["id"] if existing else f"HCL-{relation_id}-{period}"
    conn.execute(
        """INSERT INTO hedge_cost_ledger
           (id, relation_id, period, opening_cents, additions_cents, reclassified_cents, closing_cents)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(relation_id, period) DO UPDATE SET
             opening_cents = excluded.opening_cents, additions_cents = excluded.additions_cents,
             reclassified_cents = excluded.reclassified_cents, closing_cents = excluded.closing_cents""",
        (rid, relation_id, period, _cents(opening), _cents(add), _cents(reclass), _cents(closing)),
    )
    return {"opening": opening, "additions": add, "reclassified": reclass, "closing": closing}


def sync_reserve_ledger(conn: sqlite3.Connection, relation_id: str, period: str,
                        additions, reclassified=None) -> dict:
    opening = _prior_closing(conn, relation_id, period)
    existing = conn.execute(
        "SELECT * FROM reserve_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
    ).fetchone()
    if reclassified is None:
        reclass = _yuan(existing["reclassified_cents"]) if existing else Decimal("0.00")
    else:
        reclass = money(reclassified)
    add = money(additions)
    closing = money(opening + add - reclass)
    rid = existing["id"] if existing else f"RL-{relation_id}-{period}"
    conn.execute(
        """INSERT INTO reserve_ledger
           (id, relation_id, period, opening_cents, additions_cents, reclassified_cents, closing_cents)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(relation_id, period) DO UPDATE SET
             opening_cents = excluded.opening_cents,
             additions_cents = excluded.additions_cents,
             reclassified_cents = excluded.reclassified_cents,
             closing_cents = excluded.closing_cents""",
        (rid, relation_id, period, _cents(opening), _cents(add), _cents(reclass), _cents(closing)),
    )
    return {"opening": opening, "additions": add, "reclassified": reclass, "closing": closing}


def reserve_balance(conn: sqlite3.Connection, relation_id: str, period: str, fallback) -> Decimal:
    row = conn.execute(
        "SELECT closing_cents FROM reserve_ledger WHERE relation_id = ? AND period = ?",
        (relation_id, period),
    ).fetchone()
    return _yuan(row["closing_cents"]) if row else money(fallback)


def reserve_roll(conn: sqlite3.Connection, relation_id: str, period: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM reserve_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
    ).fetchone()
    if row is None:
        return None
    return {
        "period": row["period"],
        "opening": float(_yuan(row["opening_cents"])),
        "additions": float(_yuan(row["additions_cents"])),
        "reclassified": float(_yuan(row["reclassified_cents"])),
        "closing": float(_yuan(row["closing_cents"])),
    }


ENTRY_STATUS_LABEL = {
    "draft": "草稿",
    "reviewed": "已复核",
    "posted": "已过账",
    "superseded": "已作废",
    "reversed": "已冲销",
    "preview": "试算",
}


def _persisted_entries(conn: sqlite3.Connection, relation_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM journal_entry WHERE relation_id = ? ORDER BY version DESC, no ASC",
        (relation_id,),
    ).fetchall()
    if not rows:
        return []
    latest = rows[0]["version"]
    out = []
    for entry in rows:
        if entry["version"] != latest:
            continue
        lines = conn.execute(
            "SELECT * FROM journal_line WHERE entry_id = ? ORDER BY line_no", (entry["id"],)
        ).fetchall()
        out.append(
            {
                "id": entry["id"],
                "no": entry["no"],
                "status": entry["status"],
                "version": entry["version"],
                "summary": entry["summary"],
                "lines": [
                    {
                        "code": line["account_code"] or "",
                        "account": line["account_name"],
                        "debit": float(line["debit"]),
                        "credit": float(line["credit"]),
                    }
                    for line in lines
                ],
            }
        )
    return out


def _entry_payload(conn: sqlite3.Connection, row: sqlite3.Row, rel, m, val) -> tuple[list[dict], dict]:
    persisted = _persisted_entries(conn, row["id"])
    if persisted:
        head = persisted[0]
        return persisted, {
            "status": head["status"],
            "label": ENTRY_STATUS_LABEL.get(head["status"], head["status"]),
            "version": head["version"],
            "persisted": True,
        }

    if row["status"] == "terminated":
        return [], {"status": "none", "label": "已终止，无分录", "version": 0, "persisted": False}
    if row["status"] == "pending":
        return [], {"status": "none", "label": "待复核，不生成分录", "version": 0, "persisted": False}

    entries = build(rel, m, val.as_of, accounts=load_accounts())
    preview = [
        {
            "id": None,
            "no": e.no,
            "status": "preview",
            "version": 0,
            "summary": e.summary,
            "lines": [
                {
                    "code": line.code,
                    "account": line.account,
                    "debit": float(line.debit),
                    "credit": float(line.credit),
                }
                for line in e.lines
            ],
        }
        for e in entries
    ]
    return preview, {"status": "preview", "label": "试算，未生成凭证", "version": 0, "persisted": False}


def _add_months(value: date, months: int) -> date:
    import calendar

    year = value.year + (value.month - 1 + months) // 12
    month = (value.month - 1 + months) % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def amortization_view(conn: sqlite3.Connection, relation_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM amortization_schedule WHERE relation_id = ? ORDER BY seq", (relation_id,)
    ).fetchall()
    return [
        {
            "period": r["period"],
            "seq": r["seq"],
            "opening": float(_yuan(r["opening_cents"])),
            "interest": float(_yuan(r["interest_cents"])),
            "amortization": float(_yuan(r["amortization_cents"])),
            "closing": float(_yuan(r["closing_cents"])),
            "booked": bool(r["booked"]),
        }
        for r in rows
    ]


def build_amortization(conn: sqlite3.Connection, relation_id: str, user: dict,
                       rate=None, months=None) -> list[dict]:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["type"] != "fair_value":
        raise ValueError("只有公允价值套期需要摊销账面调整")

    rel = _load_relation(row)
    if "存货" in (rel.hedged.account or ""):
        raise ValueError("存货类被套期项目不适用摊销，销售时直接结转成本")
    terms = rel.instrument.terms
    if rate is None and "amort_rate" in terms:
        rate = terms["amort_rate"]
    if months is None and "amort_months" in terms:
        months = terms["amort_months"]
    if rate in (None, "") or months in (None, ""):
        raise ValueError("缺少摊销参数：请填写年利率和摊销月数，或在合约条款中配置")

    try:
        annual_rate = Decimal(str(rate))
        month_count = int(months)
    except Exception as exc:
        raise ValueError("摊销参数格式错误：利率为小数，月数为整数") from exc
    if not (Decimal("0") < annual_rate <= Decimal("1")):
        raise ValueError("年利率必须在 0 到 1 之间，例如 5% 填 0.05")
    if not (1 <= month_count <= 360):
        raise ValueError("摊销月数必须在 1 到 360 之间")

    booked = conn.execute(
        "SELECT COUNT(*) FROM amortization_schedule WHERE relation_id = ? AND booked = 1", (relation_id,)
    ).fetchone()[0]
    if booked:
        raise ValueError("摊销已开始，不能重建计划")

    val = _load_valuation(conn, relation_id)
    adjustment = measure(rel, val).carrying_adjustment
    if adjustment == 0:
        raise ValueError("本期没有账面调整，无需摊销")

    months = month_count
    rate = annual_rate / 12
    schedule = amortize(adjustment, rate, months)

    conn.execute("DELETE FROM amortization_schedule WHERE relation_id = ?", (relation_id,))
    for item in schedule:
        period = _add_months(val.as_of, item["period"] - 1).strftime("%Y-%m")
        conn.execute(
            """INSERT INTO amortization_schedule
               (id, relation_id, period, seq, opening_cents, interest_cents,
                amortization_cents, closing_cents, booked)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)""",
            (f"AM-{relation_id}-{item['period']}", relation_id, period, item["period"],
             _cents(item["opening"]), _cents(item["interest"]),
             _cents(item["amortization"]), _cents(item["closing"])),
        )

    add_audit(conn, user["name"], "建立摊销计划", relation_id,
              f"{months} 期，期初 {adjustment:,.2f}，月利率 {rate}")
    conn.commit()
    return amortization_view(conn, relation_id)


def _book_amortization(conn: sqlite3.Connection, rel, period: str, as_of: date) -> None:
    row = conn.execute(
        "SELECT * FROM amortization_schedule WHERE relation_id = ? AND period = ? AND booked = 0",
        (rel.id, period),
    ).fetchone()
    if row is None:
        return

    amount = _yuan(row["amortization_cents"])
    if amount != 0:
        accts = load_accounts()
        pl = accts["pl_fv"]
        asset_name = rel.hedged.account
        if amount > 0:
            lines = [JournalLine(pl.name, debit=money(amount), code=pl.code),
                     JournalLine(asset_name, credit=money(amount))]
        else:
            lines = [JournalLine(asset_name, debit=money(-amount)),
                     JournalLine(pl.name, credit=money(-amount), code=pl.code)]
        eid = f"JE-{rel.id}-{period.replace('-', '')}-A{row['seq']}"
        conn.execute(
            """INSERT INTO journal_entry
               (id, relation_id, period, entry_date, no, entry_type, summary, status, version, source_json)
               VALUES (?, ?, ?, ?, ?, 'amortization', ?, 'draft', 1, NULL)""",
            (eid, rel.id, period, as_of.isoformat(), f"记-{row['seq'] + 2:02d}",
             "摊销被套期项目账面调整"),
        )
        for line_no, line in enumerate(lines, start=1):
            conn.execute(
                """INSERT INTO journal_line
                   (id, entry_id, line_no, account_code, account_name, debit, credit)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (f"{eid}-{line_no}", eid, line_no, line.code, line.account,
                 str(line.debit), str(line.credit)),
            )

    conn.execute("UPDATE amortization_schedule SET booked = 1 WHERE id = ?", (row["id"],))


def generate_entries(conn: sqlite3.Connection, relation_id: str, user: dict, commit: bool = True) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] not in ("active", "warning", "rebalancing"):
        raise ValueError("只有生效的关系可以生成凭证")

    rel = _load_relation(row)
    val = _load_valuation(conn, relation_id)
    if float(val.instrument_fv) == 0 and float(val.hedged_pv) == 0:
        raise ValueError("本期估值为零，不能生成凭证")
    period_start = f"{val.as_of.strftime('%Y-%m')}-01"
    test = conn.execute(
        "SELECT 1 FROM effectiveness_test WHERE relation_id = ? AND test_date >= ? LIMIT 1",
        (relation_id, period_start),
    ).fetchone()
    if test is None:
        raise ValueError("本期尚未运行有效性测试，不能生成凭证")

    m = measure(rel, val)
    entries = build(rel, m, val.as_of, accounts=load_accounts())
    if not entries:
        raise ValueError("本期没有可生成的分录")

    period = val.as_of.strftime("%Y-%m")
    if _period_closed(conn, period):
        raise ValueError("本期已关账，不能生成或重算凭证")
    existing = conn.execute(
        "SELECT * FROM journal_entry WHERE relation_id = ? AND period = ? AND entry_type = 'period'",
        (relation_id, period),
    ).fetchall()
    if any(e["status"] in ("reviewed", "posted") for e in existing):
        raise ValueError("凭证已复核或已过账，不能重算")

    version = max([e["version"] for e in existing], default=0) + 1
    if existing:
        conn.execute(
            "UPDATE journal_entry SET status = 'superseded' WHERE relation_id = ? AND period = ? AND entry_type = 'period'",
            (relation_id, period),
        )

    source = json.dumps(
        {
            "valuation": {
                "as_of": val.as_of.isoformat(),
                "instrument_fv": str(val.instrument_fv),
                "hedged_pv": str(val.hedged_pv),
            },
            "measurement": {
                "deferred_oci": str(m.deferred_oci),
                "ineffective_pnl": str(m.ineffective_pnl),
            },
        },
        ensure_ascii=False,
    )

    stem = f"JE-{relation_id}-{period.replace('-', '')}-{version}"
    for idx, entry in enumerate(entries, start=1):
        eid = f"{stem}-{idx}"
        conn.execute(
            """INSERT INTO journal_entry
               (id, relation_id, period, entry_date, no, entry_type, summary, status, version, source_json)
               VALUES (?, ?, ?, ?, ?, 'period', ?, 'draft', ?, ?)""",
            (eid, relation_id, period, val.as_of.isoformat(), entry.no, entry.summary, version, source),
        )
        for line_no, line in enumerate(entry.lines, start=1):
            conn.execute(
                """INSERT INTO journal_line
                   (id, entry_id, line_no, account_code, account_name, debit, credit)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (f"{eid}-{line_no}", eid, line_no, line.code, line.account,
                 str(line.debit), str(line.credit)),
            )

    if rel.type.value == "fair_value":
        _book_amortization(conn, rel, period, val.as_of)
    else:
        sync_reserve_ledger(conn, relation_id, period, m.deferred_oci)
    if rel.cost_of_hedging:
        sync_hedge_cost_ledger(conn, relation_id, period, m.cost_of_hedging_oci)

    add_audit(conn, user["name"], "生成凭证", relation_id,
              f"版本 v{version}，{len(entries)} 张凭证")
    if commit:
        conn.commit()
    return get_relation(conn, relation_id)


def reclassify_hedge_cost(conn: sqlite3.Connection, relation_id: str, amount, target: str, user: dict) -> dict:
    """结转套期成本台账：转入损益或存货成本。"""
    if target not in ("inventory", "pl"):
        raise ValueError("target 只能是 inventory 或 pl")
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] not in ("active", "warning", "rebalancing"):
        raise ValueError("只有生效的关系可以结转套期成本")
    rel = _load_relation(row)
    if not rel.cost_of_hedging:
        raise ValueError("该关系未启用套期成本拆分")
    val = _load_valuation(conn, relation_id)
    period = _period_of(val)
    if _period_closed(conn, period):
        raise ValueError("本期已关账，不能结转套期成本")
    ledger = conn.execute(
        "SELECT * FROM hedge_cost_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
    ).fetchone()
    if ledger is None:
        m = measure(rel, val)
        sync_hedge_cost_ledger(conn, relation_id, period, m.cost_of_hedging_oci)
        ledger = conn.execute(
            "SELECT * FROM hedge_cost_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
        ).fetchone()
    closing = _yuan(ledger["closing_cents"])
    amt = money(amount)
    if amt <= 0:
        raise ValueError("结转金额必须大于零")
    if abs(amt) > abs(closing):
        raise ValueError(f"结转金额不能超过套期成本余额 {closing}")
    signed = amt if closing >= 0 else -amt
    entry = journal_reclassify(signed, target, val.as_of, accounts=load_accounts(), oci_role="oci_cost")
    if entry is None:
        raise ValueError("没有可结转的金额")
    count = conn.execute(
        "SELECT COUNT(*) FROM journal_entry WHERE relation_id = ? AND period = ? AND entry_type = 'reclass'",
        (relation_id, period),
    ).fetchone()[0]
    eid = f"JE-{relation_id}-{period.replace('-', '')}-CR{count + 1}"
    conn.execute(
        """INSERT INTO journal_entry
           (id, relation_id, period, entry_date, no, entry_type, summary, status, version, source_json)
           VALUES (?, ?, ?, ?, ?, 'reclass', ?, 'draft', 1, NULL)""",
        (eid, relation_id, period, val.as_of.isoformat(), f"记-{count + 2:02d}", entry.summary),
    )
    for line_no, line in enumerate(entry.lines, start=1):
        conn.execute(
            """INSERT INTO journal_line
               (id, entry_id, line_no, account_code, account_name, debit, credit)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (f"{eid}-{line_no}", eid, line_no, line.code, line.account, str(line.debit), str(line.credit)),
        )
    sync_hedge_cost_ledger(conn, relation_id, period, _yuan(ledger["additions_cents"]),
                           _yuan(ledger["reclassified_cents"]) + signed)
    add_audit(conn, user["name"], "结转套期成本", relation_id, f"结转 {signed}，目标 {target}")
    conn.commit()
    return get_relation(conn, relation_id)


def reclassify_reserve(conn: sqlite3.Connection, relation_id: str, amount, target: str, user: dict) -> dict:
    if target not in ("inventory", "pl"):
        raise ValueError("target 只能是 inventory 或 pl")
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] not in ("active", "warning", "rebalancing"):
        raise ValueError("只有生效的关系可以结转储备")

    rel = _load_relation(row)
    val = _load_valuation(conn, relation_id)
    m = measure(rel, val)
    period = _period_of(val)
    if _period_closed(conn, period):
        raise ValueError("本期已关账，不能结转储备")

    ledger = conn.execute(
        "SELECT * FROM reserve_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
    ).fetchone()
    if ledger is None:
        sync_reserve_ledger(conn, relation_id, period, m.deferred_oci)
        ledger = conn.execute(
            "SELECT * FROM reserve_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
        ).fetchone()

    closing = _yuan(ledger["closing_cents"])
    amt = money(amount)
    if amt <= 0:
        raise ValueError("结转金额必须大于零")
    if closing == 0:
        raise ValueError("没有可结转的储备余额")
    if amt > abs(closing):
        raise ValueError(f"结转金额不能超过储备余额绝对值 {abs(closing)}")
    # 结转金额由前端输入正数；借贷方向跟着储备余额的符号走。
    # 贷方余额为正：借 OCI、贷损益/存货；借方余额为负：借损益/存货、贷 OCI。
    signed = amt if closing > 0 else -amt

    entry = journal_reclassify(signed, target, val.as_of, accounts=load_accounts())
    if entry is None:
        raise ValueError("没有可结转的金额")

    count = conn.execute(
        "SELECT COUNT(*) FROM journal_entry WHERE relation_id = ? AND period = ? AND entry_type = 'reclass'",
        (relation_id, period),
    ).fetchone()[0]
    eid = f"JE-{relation_id}-{period.replace('-', '')}-R{count + 1}"
    conn.execute(
        """INSERT INTO journal_entry
           (id, relation_id, period, entry_date, no, entry_type, summary, status, version, source_json)
           VALUES (?, ?, ?, ?, ?, 'reclass', ?, 'draft', 1, NULL)""",
        (eid, relation_id, period, val.as_of.isoformat(), f"记-{count + 2:02d}", entry.summary),
    )
    for line_no, line in enumerate(entry.lines, start=1):
        conn.execute(
            """INSERT INTO journal_line
               (id, entry_id, line_no, account_code, account_name, debit, credit)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (f"{eid}-{line_no}", eid, line_no, line.code, line.account,
             str(line.debit), str(line.credit)),
        )

    sync_reserve_ledger(
        conn, relation_id, period, _yuan(ledger["additions_cents"]),
        _yuan(ledger["reclassified_cents"]) + signed,
    )
    add_audit(conn, user["name"], "结转储备", relation_id,
              f"结转 {abs(signed):,.2f}（{'贷方' if signed > 0 else '借方'}余额），目标 {target}")
    conn.commit()
    return get_relation(conn, relation_id)


def review_entries(conn: sqlite3.Connection, relation_id: str, user: dict) -> dict:
    val = _load_valuation(conn, relation_id)
    if _period_closed(conn, _period_of(val)):
        raise ValueError("本期已关账，不能复核凭证")
    rows = conn.execute(
        "SELECT * FROM journal_entry WHERE relation_id = ? AND status = 'draft'", (relation_id,)
    ).fetchall()
    if not rows:
        raise ValueError("没有待复核的凭证")
    conn.execute(
        "UPDATE journal_entry SET status = 'reviewed' WHERE relation_id = ? AND status = 'draft'",
        (relation_id,),
    )
    add_audit(conn, user["name"], "复核凭证", relation_id, f"{len(rows)} 张凭证")
    conn.commit()
    return get_relation(conn, relation_id)


def _scope_for(conn: sqlite3.Connection, user: dict | None) -> set[str] | None:
    if user and user.get("role") not in ("admin", "auditor"):
        from . import auth

        ids = set(auth.entity_ids(conn, user["id"]))
        if ids:
            return ids
    return None


def _relation_rows(conn: sqlite3.Connection, entity_ids: set[str] | None = None) -> list[sqlite3.Row]:
    order = db.app_meta(conn, "relationOrder") or []
    if entity_ids:
        placeholders = ",".join("?" for _ in entity_ids)
        rows = conn.execute(
            f"SELECT * FROM hedge_relation WHERE entity_id IN ({placeholders})",
            tuple(sorted(entity_ids)),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM hedge_relation").fetchall()
    rank = {rid: i for i, rid in enumerate(order)}
    return sorted(rows, key=lambda r: (rank.get(r["id"], 999), r["id"]))


_ALERT_LEVEL = {"high": "red", "medium": "amber", "low": "blue"}


def diagnosis_alerts(relations: list[dict]) -> list[dict]:
    """从生效/预警关系当前诊断实时生成预警清单，避免静态 alert 表过期。"""
    alerts: list[dict] = []
    for relation in relations:
        if relation.get("status") == "terminated":
            continue
        rid = relation["id"]
        causes = (relation.get("diagnosis") or {}).get("causes") or []
        for cause in causes:
            alerts.append({
                "id": f"D-{rid}-{cause.get('code', '')}",
                "level": _ALERT_LEVEL.get(cause.get("severity"), "amber"),
                "relationId": rid,
                "title": cause.get("label", ""),
                "desc": cause.get("detail", ""),
                "meta": f"实时诊断 · 估值日 {relation.get('valuationDate') or '—'}",
                "action": cause.get("action", ""),
                "status": "open",
            })
        if relation.get("status") == "warning" and not any(a["relationId"] == rid for a in alerts):
            alerts.append({
                "id": f"D-{rid}-warning", "level": "red", "relationId": rid,
                "title": "有效性结论：需再平衡", "desc": "关系处于预警状态，请复核有效性结论与套期比率。",
                "meta": f"实时诊断 · 估值日 {relation.get('valuationDate') or '—'}",
                "action": "评估再平衡或终止", "status": "open",
            })
    order = {"red": 0, "amber": 1, "blue": 2}
    alerts.sort(key=lambda a: (order.get(a["level"], 9), a["relationId"], a["title"]))
    return alerts


def bootstrap(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    scope = _scope_for(conn, user)
    relations = [relation_dict(conn, row) for row in _relation_rows(conn, scope)]
    active = [r for r in relations if r["status"] != "terminated"]

    exposures = []
    exposure_sql = "SELECT * FROM exposure ORDER BY id"
    exposure_params: tuple = ()
    if scope:
        exposure_sql = f"SELECT * FROM exposure WHERE entity_id IN ({','.join('?' for _ in scope)}) ORDER BY id"
        exposure_params = tuple(sorted(scope))
    for row in conn.execute(exposure_sql, exposure_params).fetchall():
        display = json.loads(row["display_json"] or "{}")
        exposures.append(
            {
                "id": row["id"],
                "desc": row["description"],
                "ref": row["ref"],
                "risk": RISK_LABEL.get(row["risk"], row["risk"]),
                "pair": display.get("pair", row["currency"]),
                "amountLabel": str(display.get("amountLabel", "")).replace("tonne", "吨"),
                "amount": float(row["notional"]),
                "currency": row["currency"],
                "date": row["maturity"],
                "kind": KIND_LABEL.get(row["kind"], row["kind"]),
                "hedgedPct": float(row["hedged_pct"]),
                "relationId": display.get("relationId"),
                "counterpartyEntityId": row["counterparty_entity_id"] if "counterparty_entity_id" in row.keys() else None,
                "counterpartyEntityName": (
                    (conn.execute("SELECT name FROM entity WHERE id = ?", (row["counterparty_entity_id"],)).fetchone() or {"name": ""})["name"]
                    if "counterparty_entity_id" in row.keys() and row["counterparty_entity_id"] else ""
                ),
                "status": STATUS_LABEL.get(row["status"], row["status"]),
            }
        )

    alerts = diagnosis_alerts(relations)

    window = reporting_window(conn)
    period_relations = [r for r in relations
                        if r.get("valuationDate") and window["start"] <= r["valuationDate"] <= window["end"]]
    disclosure = _disclosure(conn, period_relations)
    saved_period = _load_period_snapshot(conn, window) if window["start"] and window["end"] else None
    if saved_period:
        disclosure = saved_period.get("disclosure") or disclosure

    logs = [
        {
            "time": l["created_at"],
            "user": l["actor"],
            "action": l["action"],
            "target": l["object_id"],
            "detail": l["detail"] or "",
        }
        for l in conn.execute("SELECT * FROM audit_log ORDER BY created_at DESC, id DESC").fetchall()
    ]

    return {
        "meta": db.app_meta(conn, "meta"),
        "mode": __import__("server.mode", fromlist=["current"]).current(),
        "market": market_meta(conn),
        "closing": closing_checklist(conn, user),
        "gl": reconcile_gl(conn),
        "valuationCheck": reconcile_valuations(conn, None, user),
        "quality": data_quality(conn, user),
        "rulePacks": list_rule_packs(conn),
        "consolidation": consolidation(conn, user),
        "scenarios": scenario_definitions(),
        "approvalMatrix": approval_matrix(approval_settings(conn)["dualThreshold"]),
        "approvalSettings": approval_settings(conn),
        "ratioPolicy": ratio_policy.policy_view(conn),
        "auditRegistry": audit_registry(conn),
        "auditArchives": audit_archives(conn),
        "restoreRecords": audit_restore_records(conn),
        "periods": periods(conn, user),
        "netExposures": net_exposures(conn, user),
        "consolidatedExposure": consolidated_net_exposures(conn, user),
        "translationDifferences": translation_differences(conn, user),
        "translationReconciliation": translation_reconciliation(conn, user),
        "hedgeCosts": hedge_cost_report(conn, user),
        "hedgeCostLedger": hedge_cost_ledger_report(conn, user),
        "scenarioSettings": scenario_settings(conn),
        "consolidationReports": consolidation_reports(conn),
        "imports": __import__("server.batches", fromlist=["list_batches"]).list_batches(conn),
        "glPostBatches": __import__("server.gl_post", fromlist=["list_batches"]).list_batches(conn),
        "users": list_users(conn) if user and user.get("role") == "admin" else [],
        "entities": list_entities(conn) if user and user.get("role") == "admin" else [],
        "entityHierarchy": entity_hierarchy(conn),
        "relations": relations,
        "exposures": exposures,
        "alerts": alerts,
        "disclosure": disclosure,
        "logs": logs,
        "trend": db.app_meta(conn, "trend"),
        "trendLabels": db.app_meta(conn, "trendLabels"),
        "stats": {
            "activeRelations": len(active),
            "reserve": sum(r["valuation"]["reserve"] for r in active),
            "ineffective": sum(r["valuation"]["ineffective"] for r in active),
            "instrumentFv": sum(abs(r["valuation"]["instrumentFV"]) for r in active),
        },
    }


def _disclosure(conn: sqlite3.Connection, relations: list[dict], period: str | None = None) -> list[dict]:
    """按同一期间关系集合计算披露金额，不以工作台当前全部关系取数。"""
    period = period or reporting_window(conn)["period"]
    live = [r for r in relations if r.get("status") != "terminated"]
    reserve = sum(float(r.get("valuation", {}).get("reserve") or 0) for r in live)
    ineffective = sum(float(r.get("valuation", {}).get("ineffective") or 0) for r in live)
    instrument_fv = sum(abs(float(r.get("valuation", {}).get("instrumentFV") or 0)) for r in live)

    risk_amounts = {"fx": 0.0, "interest_rate": 0.0, "commodity": 0.0}
    risk_ids = {"fx": [], "interest_rate": [], "commodity": []}
    commodity_labels: list[str] = []
    for r in live:
        risk = r.get("riskCode") or ""
        if risk not in risk_amounts:
            continue
        risk_ids[risk].append(str(r.get("id") or ""))
        try:
            risk_amounts[risk] += float((r.get("instrument") or {}).get("notional") or 0)
        except (TypeError, ValueError):
            pass
        label = (r.get("instrument") or {}).get("notionalLabel")
        if risk == "commodity" and label:
            commodity_labels.append(str(label))

    ids = [str(r.get("id")) for r in live if r.get("id")]
    source_all = "、".join(ids) if ids else "本期无主估值关系"
    overrides = {
        "D-02": risk_amounts["fx"],
        "D-03": risk_amounts["interest_rate"],
        "D-04": round(risk_amounts["commodity"], 2),
        "D-05": round(instrument_fv, 2),
        "D-06": round(reserve, 2),
        "D-07": round(ineffective, 2),
    }
    risk_sources = {
        "D-02": "、".join(risk_ids["fx"]) if risk_ids["fx"] else "本期无外汇套期关系",
        "D-03": "、".join(risk_ids["interest_rate"]) if risk_ids["interest_rate"] else "本期无利率套期关系",
        "D-04": "、".join(risk_ids["commodity"]) if risk_ids["commodity"] else "本期无商品套期关系",
    }
    from .disclosure_template import STANDARDS
    items = []
    for row in conn.execute("SELECT * FROM disclosure_item WHERE period = ? ORDER BY code", (period,)).fetchall():
        code = row["code"]
        is_text = row["value_text"] is not None
        value = row["value_text"] if is_text else float(row["value_num"] or 0)
        source = row["source"]
        value_type = "text" if is_text else "money"
        if code in risk_sources:
            source = risk_sources[code]
            if code == "D-04" and commodity_labels:
                value = " + ".join(commodity_labels) + "（名义数量）"
                value_type = "text"
            elif code == "D-04" and any(r.get("riskCode") == "commodity" for r in live):
                value = overrides[code]
                value_type = "money"
            else:
                value = overrides[code]
                value_type = "money"
        elif code in ("D-05", "D-06", "D-07"):
            value = overrides[code]
            value_type = "money"
            source = source_all
        items.append({
            "code": code,
            "item": row["label"],
            "standard": STANDARDS.get(code, row["standard"]),
            "type": value_type,
            "value": value,
            "source": source,
            "check": "ok" if row["checked"] else "warn",
        })
    return items


def get_relation(conn: sqlite3.Connection, relation_id: str) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    return relation_dict(conn, row)


def add_audit(conn: sqlite3.Connection, actor: str, action: str, object_id: str, detail: str) -> None:
    from . import audit

    audit.append(conn, actor, action, "relation", object_id, detail)


def run_test(conn: sqlite3.Connection, relation_id: str, actor: str = "陈可", commit: bool = True) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)

    if row["status"] == "pending":
        raise ValueError("关系待复核，审批通过后才能运行测试")

    val = _load_valuation(conn, relation_id)
    if float(val.instrument_fv) == 0 and float(val.hedged_pv) == 0:
        raise ValueError("本期估值为零，请先导入估值或按市场重估")
    if _period_closed(conn, _period_of(val)):
        raise ValueError("本期已关账，不能运行有效性测试")

    rel = _load_relation(row)
    val = _load_valuation(conn, relation_id)
    method_state = _effectiveness_method_state(conn, row, rel)
    method_metrics = effectiveness_methods.metrics(
        method_state["code"], val.instrument_fv, val.hedged_pv, method_state["observations"])
    if method_state["code"] == "regression" and not method_metrics["available"]:
        raise ValueError("回归分析法数据不足：" + "；".join(method_metrics.get("notes") or []))
    eff = assess_effectiveness(rel, val)
    m = measure(rel, val)

    conn.execute(
        """INSERT INTO effectiveness_test
           (id, relation_id, test_date, method, economic_ok, credit_ok, ratio_ok,
            offset_ratio, r2, ineffective, conclusion, label, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            f"T-{relation_id}-{datetime.now().strftime('%H%M%S%f')}", relation_id, val.as_of.isoformat(),
            method_state["label"], 1 if eff.economic else 0, 1 if eff.credit_ok else 0, 1 if eff.ratio_ok else 0,
            float(method_metrics["offset"]), method_metrics.get("r2"), float(m.ineffective_pnl),
            eff.conclusion.value, eff.conclusion.label, "；".join(method_metrics.get("notes") or []) or None,
        ),
    )
    add_audit(conn, actor, "运行有效性测试", relation_id,
              f"方法 {method_state['label']}；抵销比率 {method_metrics['offset']:.2%}，结论{eff.conclusion.label}")
    if commit:
        conn.commit()
    return get_relation(conn, relation_id)


def create_relation(conn: sqlite3.Connection, payload: dict, actor: str = "陈可") -> dict:
    exposure = conn.execute("SELECT * FROM exposure WHERE id = ?", (payload.get("exposureId"),)).fetchone()
    if exposure is None:
        raise ValueError("敞口不存在")
    display = json.loads(exposure["display_json"] or "{}")

    as_of = (db.app_meta(conn, "meta") or {}).get("asOf", date.today().isoformat())
    if _period_closed(conn, str(as_of)[:7]):
        raise ValueError("本期已关账，不能新增本期套期关系")
    rows = conn.execute("SELECT id FROM hedge_relation WHERE id LIKE 'H-2026-%'").fetchall()
    seq = max([int(r["id"].split("-")[-1]) for r in rows] + [50]) + 1
    rel_id = f"H-2026-{seq:03d}"

    hedge_type = payload.get("hedgeType", "cash_flow")
    if hedge_type not in ("cash_flow", "fair_value"):
        raise ValueError("套期类型只能是现金流量套期或公允价值套期")
    if hedge_type == "fair_value" and exposure["kind"] not in ("asset", "liability"):
        raise ValueError("公允价值套期的被套期项目必须是已确认资产或负债")

    notional = float(payload.get("notional") or exposure["notional"])
    kind_label = payload.get("type", "远期")
    kind = INSTRUMENT_CODE.get(kind_label, "forward")
    ratio = round(notional / float(exposure["notional"]), 4)
    ref = f"NEW-{rel_id}"

    account = payload.get("account") or ""
    if not account:
        if exposure["kind"] == "asset":
            account = "存货" if exposure["risk"] == "commodity" else "贷款"
        elif exposure["kind"] == "liability":
            account = "借款"
        else:
            account = "被套期项目"

    terms = {}
    if payload.get("amortRate") not in (None, ""):
        terms["amort_rate"] = str(payload["amortRate"])
    if payload.get("amortMonths") not in (None, ""):
        terms["amort_months"] = str(payload["amortMonths"])

    relation = {
        "id": rel_id,
        "name": f"{exposure['description']}套期",
        "entity": dict(conn.execute("SELECT name FROM entity WHERE id = ?", (exposure["entity_id"],)).fetchone())["name"],
        "type": hedge_type,
        "hedged": {
            "ref": exposure["ref"],
            "description": exposure["description"],
            "kind": exposure["kind"],
            "notional": float(exposure["notional"]),
            "currency": exposure["currency"],
            "maturity": exposure["maturity"],
            "risk": exposure["risk"],
            "account": account,
            "is_probable": True,
        },
        "instrument": {
            "ref": ref,
            "description": f"{kind_label}合约",
            "kind": kind,
            "notional": notional,
            "currency": exposure["currency"],
            "start": as_of,
            "end": exposure["maturity"],
            "counterparty": payload.get("counterparty", "中国银行宁波分行"),
            "credit_rating": "AA+",
            "terms": terms,
        },
        "ratio": ratio,
        "designated_on": as_of,
        "method": "美元抵销法 + 基差分析" if hedge_type == "fair_value" else "定性经济关系分析 + 美元抵销法",
        "correlation": 0.95,
    }
    ratio_policy.snapshot_relation(conn, relation)

    conn.execute(
        """INSERT INTO instrument
           (id, ref, kind, notional, currency, start_date, end_date, counterparty,
            credit_rating, is_derivative, is_written_option, description)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'AA+', 1, 0, ?)""",
        (ref, ref, kind, notional, exposure["currency"], as_of, exposure["maturity"],
         payload.get("counterparty", "中国银行宁波分行"), f"{kind_label}合约"),
    )
    conn.execute(
        """INSERT INTO hedge_relation
           (id, name, entity_id, type, status, exposure_id, instrument_id, ratio,
            designated_on, method, risk, pair, objective, strategy,
            ineffective_reason, ratio_basis, payload_json, display_json,
            doc_complete, doc_status, version)
           VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'pending', 1)""",
        (
            rel_id, relation["name"], exposure["entity_id"], hedge_type, exposure["id"], ref, ratio,
            as_of, relation["method"], exposure["risk"], display.get("pair", exposure["currency"]),
            f"对冲{exposure['description']}的{RISK_LABEL.get(exposure['risk'], exposure['risk'])}。",
            f"按敞口金额 {notional:,.0f} 指定{kind_label}，期限与敞口到期日匹配。",
            "工具与项目的期限或点数存在小幅差异。",
            f"工具名义金额 {notional:,.0f} 与敞口 {float(exposure['notional']):,.0f} 之比为 {ratio}。",
            json.dumps(relation, ensure_ascii=False),
            json.dumps({"amountLabel": display.get("amountLabel", ""), "notionalLabel": f"{notional:,.0f}",
                        "rate": payload.get("rate", ""), "instrumentKindLabel": kind_label,
                        "creditRating": "AA+"}, ensure_ascii=False),
        ),
    )
    conn.execute(
        """INSERT INTO valuation (id, relation_id, as_of, instrument_fv, hedged_pv)
           VALUES (?, ?, ?, 0, 0)""",
        (f"V-{rel_id}", rel_id, as_of),
    )
    conn.execute(
        "UPDATE exposure SET hedged_pct = ?, status = ?, display_json = ? WHERE id = ?",
        (
            min(1.0, ratio),
            "hedged" if ratio >= 0.999 else "partial",
            json.dumps({**display, "relationId": rel_id}, ensure_ascii=False),
            exposure["id"],
        ),
    )
    add_audit(conn, actor, "指定套期关系", rel_id, f"新建于 {as_of}，待复核")
    conn.commit()
    return get_relation(conn, rel_id)



EXPORT_HEADER = ["凭证号", "日期", "期间", "摘要", "关系编号", "科目编码", "科目名称", "借方", "贷方"]


def export_entries_csv(conn: sqlite3.Connection, period: str | None = None,
                       relation_id: str | None = None) -> tuple[str, int, int]:
    """导出已复核或已过账的凭证，返回 (CSV 文本, 空编码行数, 行数)。"""
    where = ["e.status IN ('reviewed','posted')"]
    params: list = []
    if relation_id:
        where.append("e.relation_id = ?")
        params.append(relation_id)
    if period:
        where.append("e.period = ?")
        params.append(period)

    sql = (
        "SELECT e.no, e.entry_date, e.period, e.summary, e.relation_id, "
        "l.account_code, l.account_name, l.debit, l.credit "
        "FROM journal_entry e JOIN journal_line l ON l.entry_id = e.id "
        "WHERE " + " AND ".join(where) +
        " ORDER BY e.period, e.relation_id, e.no, l.line_no"
    )
    rows = conn.execute(sql, params).fetchall()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(EXPORT_HEADER)
    warnings = 0
    for row in rows:
        code = (row["account_code"] or "").strip()
        if not code:
            warnings += 1
        writer.writerow([
            row["no"], row["entry_date"], row["period"], row["summary"], row["relation_id"],
            code, row["account_name"],
            f"{Decimal(str(row['debit'])):.2f}", f"{Decimal(str(row['credit'])):.2f}",
        ])
    return buffer.getvalue(), warnings, len(rows)


def _period_closed(conn: sqlite3.Connection, period: str) -> bool:
    row = conn.execute("SELECT status FROM period_close WHERE period = ?", (period,)).fetchone()
    return bool(row and row["status"] == "closed")


INSTRUMENT_HEADER = ["合约号", "类型", "名义金额", "币种", "起始日", "到期日", "对手方", "信用评级", "描述"]
INSTRUMENT_KIND_MAP = {
    "远期": "forward",
    "期权": "option",
    "互换": "swap",
    "期货": "futures",
    "非衍生工具": "non_derivative",
}


def instrument_template_csv() -> str:
    return ",".join(INSTRUMENT_HEADER) + "\n"


def parse_instrument_csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValueError("合约文件为空或缺少表头")
    fields = [f.strip() for f in reader.fieldnames]
    missing = [h for h in INSTRUMENT_HEADER if h not in fields]
    if missing:
        raise ValueError("缺少列：" + "、".join(missing))

    rows, errors, seen = [], [], set()
    for line_no, raw in enumerate(reader, start=2):
        if not any((v or "").strip() for v in raw.values()):
            continue

        def get(key):
            return (raw.get(key) or "").strip()

        ref = get("合约号")
        if not ref:
            errors.append(f"第 {line_no} 行缺少合约号")
            continue
        if ref in seen:
            errors.append(f"第 {line_no} 行合约号重复：{ref}")
            continue
        seen.add(ref)

        kind_label = get("类型")
        if kind_label not in INSTRUMENT_KIND_MAP:
            errors.append(f"第 {line_no} 行类型不支持：{kind_label}")
            continue

        currency = get("币种").upper()
        if len(currency) != 3 or not currency.isalpha():
            errors.append(f"第 {line_no} 行币种不合法：{currency}")
            continue

        try:
            notional = money(get("名义金额"))
            start = date.fromisoformat(get("起始日"))
            end = date.fromisoformat(get("到期日"))
        except Exception:
            errors.append(f"第 {line_no} 行金额或日期格式错误")
            continue
        if notional <= 0:
            errors.append(f"第 {line_no} 行名义金额必须大于零")
            continue
        if end <= start:
            errors.append(f"第 {line_no} 行到期日必须晚于起始日")
            continue

        rows.append({
            "ref": ref,
            "kind": INSTRUMENT_KIND_MAP[kind_label],
            "kind_label": kind_label,
            "notional": notional,
            "currency": currency,
            "start": start,
            "end": end,
            "counterparty": get("对手方") or "未填写",
            "rating": get("信用评级") or "AA",
            "description": get("描述") or f"{kind_label}合约",
        })

    if errors:
        raise ValueError("；".join(errors))
    if not rows:
        raise ValueError("合约文件没有数据行")
    return rows


def import_instruments(conn: sqlite3.Connection, rows: list[dict], user: dict) -> dict:
    from . import batches

    created = updated = 0
    restores: list[dict] = []
    deletes: list[dict] = []
    for row in rows:
        existing = conn.execute("SELECT * FROM instrument WHERE id = ?", (row["ref"],)).fetchone()
        if existing:
            restores.append({"table": "instrument", "row": dict(existing)})
        else:
            deletes.append({"table": "instrument", "id": row["ref"]})
        is_derivative = 0 if row["kind"] == "non_derivative" else 1
        if existing:
            conn.execute(
                """UPDATE instrument
                   SET kind = ?, notional = ?, currency = ?, start_date = ?, end_date = ?,
                       counterparty = ?, credit_rating = ?, is_derivative = ?, description = ?
                   WHERE id = ?""",
                (row["kind"], str(row["notional"]), row["currency"], row["start"].isoformat(),
                 row["end"].isoformat(), row["counterparty"], row["rating"], is_derivative,
                 row["description"], row["ref"]),
            )
            updated += 1
        else:
            conn.execute(
                """INSERT INTO instrument
                   (id, ref, kind, notional, currency, start_date, end_date, counterparty,
                    credit_rating, is_derivative, is_written_option, description)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)""",
                (row["ref"], row["ref"], row["kind"], str(row["notional"]), row["currency"],
                 row["start"].isoformat(), row["end"].isoformat(), row["counterparty"],
                 row["rating"], is_derivative, row["description"]),
            )
            created += 1

    batch_id = batches.record(conn, "instrument", user,
                              {"created": created, "updated": updated},
                              deletes, restores)
    add_audit(conn, user["name"], "导入合约", "INSTRUMENT",
              f"新增 {created}，更新 {updated}，共 {len(rows)} 行，批次 {batch_id}")
    conn.commit()
    return {"created": created, "updated": updated, "total": len(rows), "batchId": batch_id}


def net_exposures(conn: sqlite3.Connection, user: dict | None = None) -> list[dict]:
    scope = _scope_for(conn, user)
    if scope:
        placeholders = ",".join("?" for _ in scope)
        rows = conn.execute(
            f"""SELECT * FROM exposure WHERE risk = 'fx' AND status != 'closed'
                AND entity_id IN ({placeholders}) ORDER BY currency, maturity""",
            tuple(sorted(scope)),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM exposure WHERE risk = 'fx' AND status != 'closed' ORDER BY currency, maturity"
        ).fetchall()
    buckets: dict[tuple, dict] = {}
    for row in rows:
        display = json.loads(row["display_json"] or "{}")
        direction = display.get("direction") or ("付" if row["kind"] == "liability" else "收")
        bucket = row["maturity"][:7]
        key = (row["currency"], bucket)
        item = buckets.get(key)
        if item is None:
            item = {"currency": row["currency"], "bucket": bucket, "inflow": 0.0,
                    "outflow": 0.0, "eliminated": 0.0, "count": 0, "ids": []}
            buckets[key] = item
        amount = float(row["notional"])
        if direction == "付":
            item["outflow"] += amount
        else:
            item["inflow"] += amount
        item["count"] += 1
        item["ids"].append(row["id"])

    period = ((db.app_meta(conn, "meta") or {}).get("asOf") or "")[:7]
    eliminations = conn.execute(
        "SELECT * FROM consolidation_elimination WHERE period = ? AND effect = 'exposure' ORDER BY created_at",
        (period,),
    ).fetchall()
    for elimination in eliminations:
        refs = [part.strip() for part in (elimination["reference"] or "").replace(",", "+").split("+") if part.strip()]
        for ref in refs:
            exposure = conn.execute("SELECT * FROM exposure WHERE ref = ?", (ref,)).fetchone()
            if exposure is None:
                continue
            amount = min(float(elimination["amount"]), float(exposure["notional"]))
            display = json.loads(exposure["display_json"] or "{}")
            direction = display.get("direction") or ("付" if exposure["kind"] == "liability" else "收")
            key = (exposure["currency"], exposure["maturity"][:7])
            item = buckets.get(key)
            if item is None:
                continue
            if direction == "付":
                item["outflow"] = max(0.0, item["outflow"] - amount)
            else:
                item["inflow"] = max(0.0, item["inflow"] - amount)
            item["eliminated"] += amount

    result = []
    for item in buckets.values():
        item["net"] = round(item["inflow"] - item["outflow"], 2)
        item["eliminated"] = round(item["eliminated"], 2)
        result.append(item)
    return sorted(result, key=lambda x: (x["currency"], x["bucket"]))


def consolidated_net_exposures(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    """将抵销后的净敞口按集团报告货币 CNY 重算。"""
    rows = []
    for item in net_exposures(conn, user):
        rate = fx_rate(conn, item["currency"])
        rows.append({
            "currency": item["currency"], "bucket": item["bucket"], "fxRate": rate,
            "count": item["count"],
            "inflow": round(item["inflow"] * rate, 2),
            "outflow": round(item["outflow"] * rate, 2),
            "eliminated": round(item["eliminated"] * rate, 2),
            "net": round(item["net"] * rate, 2),
        })
    return {
        "groupCurrency": "CNY",
        "rows": sorted(rows, key=lambda x: (x["bucket"], x["currency"])),
        "summary": {
            "inflow": round(sum(r["inflow"] for r in rows), 2),
            "outflow": round(sum(r["outflow"] for r in rows), 2),
            "eliminated": round(sum(r["eliminated"] for r in rows), 2),
            "net": round(sum(r["net"] for r in rows), 2),
        },
    }


def translation_differences(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    """外币报表折算差额：按净投资关系的历史汇率与期末汇率计算。"""
    meta = db.app_meta(conn, "meta") or {}
    period = (meta.get("asOf") or "")[:7]
    scope = _scope_for(conn, user)
    rows = []
    for row in conn.execute("SELECT * FROM hedge_relation WHERE type = 'net_investment' ORDER BY id").fetchall():
        if scope and row["entity_id"] not in scope:
            continue
        payload = json.loads(row["payload_json"] or "{}")
        hedged = payload.get("hedged") or {}
        terms = (payload.get("instrument") or {}).get("terms") or {}
        currency = (hedged.get("currency") or "USD").upper()
        inception_text = terms.get("inception_spot") or terms.get("inception_rate")
        if not inception_text:
            continue
        try:
            inception = Decimal(str(inception_text))
            current = Decimal(str(fx_rate(conn, currency)))
            notional = money(hedged.get("notional") or 0)
            difference = money(notional * (current - inception))
        except Exception:
            continue
        reserve = 0.0
        try:
            rel = _load_relation(row)
            val = _load_valuation(conn, row["id"])
            reserve = float(reserve_balance(conn, row["id"], period, measure(rel, val).deferred_oci))
        except Exception:
            pass
        rows.append({
            "relationId": row["id"], "name": row["name"],
            "entity": (conn.execute("SELECT name FROM entity WHERE id = ?", (row["entity_id"],)).fetchone() or {"name": ""})["name"],
            "currency": currency, "notional": float(notional),
            "inceptionRate": float(inception), "currentRate": float(current),
            "translationDifference": float(difference), "hedgeReserve": round(reserve, 2),
            "status": row["status"],
        })
    return {
        "period": period, "groupCurrency": "CNY", "rows": rows,
        "summary": {"count": len(rows),
                    "translationDifference": round(sum(r["translationDifference"] for r in rows), 2),
                    "hedgeReserve": round(sum(r["hedgeReserve"] for r in rows), 2)},
    }


def hedge_cost_report(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    """多币种套期成本：远期点/期权时间价值 + 折算为集团报告货币。"""
    meta = db.app_meta(conn, "meta") or {}
    period = (meta.get("asOf") or "")[:7]
    scope = _scope_for(conn, user)
    try:
        mkt = market(conn)
    except ValueError:
        # 任务账簿可能没有可用行情；页面仍需打开，缺失由数据质量页提示。
        mkt = None
    rows = []
    for row in conn.execute("SELECT * FROM hedge_relation ORDER BY id").fetchall():
        if scope and row["entity_id"] not in scope:
            continue
        payload = json.loads(row["payload_json"] or "{}")
        if not payload.get("cost_of_hedging"):
            continue
        rel = _load_relation(row)
        val = _load_valuation(conn, row["id"])
        instrument = rel.instrument
        source = "估值快照"
        try:
            if val.spot_component is not None:
                spot = val.spot_component
                cost = money(val.instrument_fv - spot)
            elif instrument.kind is InstrumentKind.FORWARD and rel.hedged.risk is RiskType.FX:
                spot = fx_spot_component(rel, mkt)
                cost = money(val.instrument_fv - spot)
                source = "即期/远期行情拆分"
            elif instrument.kind is InstrumentKind.OPTION:
                spot = option_time_value(rel, mkt)
                cost = spot
                source = "期权时间价值"
            else:
                continue
            currency = instrument.currency
            rate = fx_rate(conn, currency)
            rows.append({
                "relationId": row["id"], "name": row["name"],
                "entity": (conn.execute("SELECT name FROM entity WHERE id = ?", (row["entity_id"],)).fetchone() or {"name": ""})["name"],
                "type": row["type"], "instrumentKind": instrument.kind.value,
                "currency": currency, "fxRate": rate,
                "instrumentFV": float(val.instrument_fv),
                "spotComponent": float(spot), "costOfHedging": float(cost),
                "costOfHedgingCny": round(float(cost) * rate, 2),
                "source": source, "period": period,
            })
        except Exception as exc:
            rows.append({"relationId": row["id"], "name": row["name"], "error": str(exc)})
    ok = [r for r in rows if "error" not in r]
    return {"period": period, "groupCurrency": "CNY", "rows": rows,
            "summary": {"count": len(ok), "costOfHedging": round(sum(r["costOfHedging"] for r in ok), 2),
                        "costOfHedgingCny": round(sum(r["costOfHedgingCny"] for r in ok), 2)}}


def translation_reconciliation(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    """外币报表折算差额与净投资套期储备的勾稽检查。"""
    report = translation_differences(conn, user)
    rows = []
    for row in report.get("rows", []):
        gap = round(float(row["translationDifference"]) + float(row["hedgeReserve"]), 2)
        tolerance = max(1.0, abs(float(row["translationDifference"])) * 0.01)
        rows.append({
            **row,
            "netOciImpact": gap,
            "difference": gap,
            "status": "balanced" if abs(gap) <= tolerance else "gap",
        })
    balanced = sum(1 for r in rows if r["status"] == "balanced")
    return {
        "period": report["period"], "groupCurrency": report["groupCurrency"], "rows": rows,
        "summary": {
            "count": len(rows), "balanced": balanced, "gaps": len(rows) - balanced,
            "translationDifference": report["summary"]["translationDifference"],
            "hedgeReserve": report["summary"]["hedgeReserve"],
            "netOciImpact": round(sum(r["netOciImpact"] for r in rows), 2),
        },
    }


def save_consolidation_report(conn: sqlite3.Connection, user: dict, note: str = "") -> dict:
    """生成并保存一个不可变的合并报表快照版本。"""
    import hashlib
    from . import audit

    meta = db.app_meta(conn, "meta") or {}
    period = (meta.get("asOf") or "")[:7]
    previous = conn.execute(
        "SELECT COALESCE(MAX(version), 0) FROM consolidation_report_version WHERE period = ?", (period,)
    ).fetchone()[0]
    version = int(previous) + 1
    snapshot = {
        "period": period, "groupCurrency": "CNY",
        "consolidation": consolidation(conn, user),
        "consolidatedExposure": consolidated_net_exposures(conn, user),
        "translationDifferences": translation_differences(conn, user),
        "translationReconciliation": translation_reconciliation(conn, user),
        "hedgeCosts": hedge_cost_report(conn, user),
        "hedgeCostLedger": hedge_cost_ledger_report(conn, user),
    }
    body = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    snapshot_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()
    snapshot.update({"version": version, "generatedBy": user["name"],
                     "generatedAt": datetime.now().isoformat(timespec="seconds"),
                     "snapshotHash": snapshot_hash})
    record_id = f"CRV-{period}-{version:04d}"
    conn.execute(
        """INSERT INTO consolidation_report_version
           (id, period, version, generated_by, generated_at, snapshot_hash, snapshot_json, note)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (record_id, period, version, user["name"], snapshot["generatedAt"], snapshot_hash,
         json.dumps(snapshot, ensure_ascii=False), note or ""),
    )
    audit.append(conn, user["name"], "生成合并报表版本", "consolidation_report", record_id,
                 f"期间 {period}，版本 v{version}，哈希 {snapshot_hash[:16]}")
    conn.commit()
    return {"id": record_id, "period": period, "version": version,
            "generatedBy": user["name"], "generatedAt": snapshot["generatedAt"],
            "snapshotHash": snapshot_hash, "note": note or ""}


def consolidation_reports(conn: sqlite3.Connection, period: str | None = None) -> list[dict]:
    if period is None:
        period = ((db.app_meta(conn, "meta") or {}).get("asOf") or "")[:7]
    rows = conn.execute(
        "SELECT * FROM consolidation_report_version WHERE period = ? ORDER BY version DESC", (period,)
    ).fetchall()
    return [{"id": r["id"], "period": r["period"], "version": r["version"],
             "generatedBy": r["generated_by"], "generatedAt": r["generated_at"],
             "snapshotHash": r["snapshot_hash"], "note": r["note"] or ""} for r in rows]


def get_consolidation_report(conn: sqlite3.Connection, report_id: str) -> dict:
    row = conn.execute("SELECT * FROM consolidation_report_version WHERE id = ?", (report_id,)).fetchone()
    if row is None:
        raise KeyError(report_id)
    return json.loads(row["snapshot_json"])


def hedge_cost_ledger_report(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    report = hedge_cost_report(conn, user)
    rows = []
    for row in report.get("rows", []):
        if "error" in row:
            rows.append(row)
            continue
        period = row.get("period")
        ledger = conn.execute(
            "SELECT * FROM hedge_cost_ledger WHERE relation_id = ? AND period = ?",
            (row["relationId"], period),
        ).fetchone()
        if ledger:
            opening = _yuan(ledger["opening_cents"]); additions = _yuan(ledger["additions_cents"])
            reclassified = _yuan(ledger["reclassified_cents"]); closing = _yuan(ledger["closing_cents"])
            persisted = True
        else:
            opening = _prior_hedge_cost_closing(conn, row["relationId"], period)
            additions = money(row["costOfHedging"]); reclassified = Decimal("0.00")
            closing = money(opening + additions)
            persisted = False
        rows.append({
            **row, "opening": float(opening), "additions": float(additions),
            "reclassified": float(reclassified), "closing": float(closing), "persisted": persisted,
        })
    return {"period": report["period"], "groupCurrency": "CNY", "rows": rows,
            "summary": {"count": len(rows),
                        "closing": round(sum(r.get("closing", 0) for r in rows if "error" not in r), 2),
                        "unpersisted": sum(1 for r in rows if "error" not in r and not r.get("persisted"))}}


def compare_consolidation_reports(conn: sqlite3.Connection, left_id: str, right_id: str) -> dict:
    """比较两个合并报表版本；左侧为基准，右侧为对比版本。"""
    left = get_consolidation_report(conn, left_id)
    right = get_consolidation_report(conn, right_id)

    def summary(pkg):
        cons = pkg.get("consolidation") or {}
        exposure = pkg.get("consolidatedExposure") or {}
        trans = pkg.get("translationDifferences") or {}
        costs = pkg.get("hedgeCosts") or {}
        return {
            "grossReserve": cons.get("grossSummary", {}).get("reserve", 0),
            "netReserve": cons.get("netSummary", {}).get("reserve", 0),
            "eliminatedReserve": cons.get("eliminationSummary", {}).get("reserve", 0),
            "exposure": exposure.get("summary", {}).get("net", 0),
            "translation": trans.get("summary", {}).get("translationDifference", 0),
            "hedgeCost": costs.get("summary", {}).get("costOfHedgingCny", 0),
        }

    def metric(key, label, ls, rs):
        l, r = float(ls.get(key, 0)), float(rs.get(key, 0))
        return {"key": key, "label": label, "left": round(l, 2), "right": round(r, 2),
                "delta": round(r - l, 2)}

    ls, rs = summary(left), summary(right)
    metrics = [
        metric("grossReserve", "抵销前储备", ls, rs),
        metric("netReserve", "合并净储备", ls, rs),
        metric("eliminatedReserve", "抵销储备", ls, rs),
        metric("exposure", "集团净敞口", ls, rs),
        metric("translation", "外币折算差额", ls, rs),
        metric("hedgeCost", "套期成本", ls, rs),
    ]

    def entity_map(pkg):
        return {e.get("id"): e for e in (pkg.get("consolidation") or {}).get("entities", [])}

    le, re = entity_map(left), entity_map(right)
    entities = []
    for eid in sorted(set(le) | set(re), key=lambda x: (x is None, x)):
        a = le.get(eid) or {}
        b = re.get(eid) or {}
        row = {"entityId": eid, "name": b.get("name") or a.get("name") or ""}
        for key in ("reserve", "ineffective", "exposureAmount"):
            lv = float(a.get(key, 0) or 0); rv = float(b.get(key, 0) or 0)
            row[f"{key}Left"], row[f"{key}Right"], row[f"{key}Delta"] = round(lv, 2), round(rv, 2), round(rv - lv, 2)
        entities.append(row)

    def elim_map(pkg):
        return {e.get("id"): e for e in (pkg.get("consolidation") or {}).get("eliminations", [])}

    elim_left, elim_right = elim_map(left), elim_map(right)
    added = [elim_right[i] for i in sorted(set(elim_right) - set(elim_left))]
    removed = [elim_left[i] for i in sorted(set(elim_left) - set(elim_right))]
    changed = []
    for eid in sorted(set(elim_left) & set(elim_right)):
        a, b = elim_left[eid], elim_right[eid]
        if any(a.get(k) != b.get(k) for k in ("fromEntityId", "toEntityId", "effect", "groupAmount", "reference")):
            changed.append({"id": eid, "left": a, "right": b})
    return {
        "left": {"id": left.get("id") or left_id, "version": left.get("version"), "generatedAt": left.get("generatedAt")},
        "right": {"id": right.get("id") or right_id, "version": right.get("version"), "generatedAt": right.get("generatedAt")},
        "metrics": metrics, "entities": entities,
        "eliminations": {"added": added, "removed": removed, "changed": changed},
    }


def get_consolidation_report(conn: sqlite3.Connection, report_id: str) -> dict:
    row = conn.execute("SELECT * FROM consolidation_report_version WHERE id = ?", (report_id,)).fetchone()
    if row is None:
        raise KeyError(report_id)
    return json.loads(row["snapshot_json"])


def hedge_cost_ledger_report(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    report = hedge_cost_report(conn, user)
    rows = []
    for row in report.get("rows", []):
        if "error" in row:
            rows.append(row)
            continue
        period = row.get("period")
        ledger = conn.execute(
            "SELECT * FROM hedge_cost_ledger WHERE relation_id = ? AND period = ?",
            (row["relationId"], period),
        ).fetchone()
        if ledger:
            opening = _yuan(ledger["opening_cents"]); additions = _yuan(ledger["additions_cents"])
            reclassified = _yuan(ledger["reclassified_cents"]); closing = _yuan(ledger["closing_cents"])
            persisted = True
        else:
            opening = _prior_hedge_cost_closing(conn, row["relationId"], period)
            additions = money(row["costOfHedging"]); reclassified = Decimal("0.00")
            closing = money(opening + additions)
            persisted = False
        rows.append({
            **row, "opening": float(opening), "additions": float(additions),
            "reclassified": float(reclassified), "closing": float(closing), "persisted": persisted,
        })
    return {"period": report["period"], "groupCurrency": "CNY", "rows": rows,
            "summary": {"count": len(rows),
                        "closing": round(sum(r.get("closing", 0) for r in rows if "error" not in r), 2),
                        "unpersisted": sum(1 for r in rows if "error" not in r and not r.get("persisted"))}}


def list_instruments(conn: sqlite3.Connection) -> list[dict]:
    return [
        {
            "ref": r["ref"],
            "kind": r["kind"],
            "notional": float(r["notional"]),
            "currency": r["currency"],
            "start": r["start_date"],
            "end": r["end_date"],
            "counterparty": r["counterparty"],
            "rating": r["credit_rating"],
            "description": r["description"] or "",
        }
        for r in conn.execute("SELECT * FROM instrument ORDER BY ref").fetchall()
    ]


EXPOSURE_HEADER = ["主体", "单据号", "描述", "类型", "风险", "币种", "金额", "单位", "标的", "到期日", "是否极可能"]
KIND_MAP = {
    "已确认资产": "asset",
    "已确认负债": "liability",
    "确定承诺": "firm_commitment",
    "极可能发生的预期交易": "forecast",
    "境外经营净投资": "net_investment",
}
RISK_MAP = {"外汇风险": "fx", "利率风险": "interest_rate", "商品价格风险": "commodity", "信用风险": "credit"}


def exposure_template_csv() -> str:
    return ",".join(EXPOSURE_HEADER + ["方向"]) + "\n"


def parse_exposure_csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValueError("敞口文件为空或缺少表头")
    fields = [f.strip() for f in reader.fieldnames]
    missing = [h for h in EXPOSURE_HEADER if h not in fields]
    if missing:
        raise ValueError("缺少列：" + "、".join(missing))

    rows, errors, seen = [], [], set()
    for line_no, raw in enumerate(reader, start=2):
        if not any((v or "").strip() for v in raw.values()):
            continue

        def get(key):
            return (raw.get(key) or "").strip()

        ref = get("单据号")
        if not ref:
            errors.append(f"第 {line_no} 行缺少单据号")
            continue
        if ref in seen:
            errors.append(f"第 {line_no} 行单据号重复：{ref}")
            continue
        seen.add(ref)

        kind_label, risk_label = get("类型"), get("风险")
        if kind_label not in KIND_MAP:
            errors.append(f"第 {line_no} 行类型不支持：{kind_label}")
            continue
        if risk_label not in RISK_MAP:
            errors.append(f"第 {line_no} 行风险不支持：{risk_label}")
            continue

        currency = get("币种").upper()
        if len(currency) != 3 or not currency.isalpha():
            errors.append(f"第 {line_no} 行币种不合法：{currency}")
            continue

        try:
            amount = money(get("金额"))
            maturity = date.fromisoformat(get("到期日"))
        except Exception:
            errors.append(f"第 {line_no} 行金额或日期格式错误")
            continue
        if amount <= 0:
            errors.append(f"第 {line_no} 行金额必须大于零")
            continue

        direction = get("方向")
        if direction and direction not in ("收", "付"):
            errors.append(f"第 {line_no} 行方向只能填收或付")
            continue
        if not direction:
            direction = "付" if KIND_MAP[kind_label] in ("liability",) else "收"

        probable = get("是否极可能") or "是"
        if probable not in ("是", "否"):
            errors.append(f"第 {line_no} 行“是否极可能”只能填是或否")
            continue

        rows.append({
            "entity": get("主体"),
            "ref": ref,
            "description": get("描述") or ref,
            "kind": KIND_MAP[kind_label],
            "kind_label": kind_label,
            "risk": RISK_MAP[risk_label],
            "currency": currency,
            "amount": amount,
            "unit": get("单位"),
            "pair": get("标的"),
            "maturity": maturity,
            "is_probable": 1 if probable == "是" else 0,
            "direction": direction,
        })

    if errors:
        raise ValueError("；".join(errors))
    if not rows:
        raise ValueError("敞口文件没有数据行")
    return rows


def import_exposures(conn: sqlite3.Connection, rows: list[dict], user: dict) -> dict:
    names = {r["entity"] for r in rows}
    known = {r["name"] for r in conn.execute("SELECT name FROM entity").fetchall()}
    missing = names - known
    if missing:
        raise ValueError("主体不存在：" + "、".join(sorted(missing)))

    scope = _scope_for(conn, user)
    if scope:
        allowed_names = {
            r["name"] for r in conn.execute(
                f"SELECT name FROM entity WHERE id IN ({','.join('?' for _ in scope)})",
                tuple(sorted(scope)),
            ).fetchall()
        }
        outside = names - allowed_names
        if outside:
            raise ValueError(
                "主体不在你的数据范围：" + "、".join(sorted(outside))
                + "；请让管理员在系统设置里分配主体，或改用管理员账号导入"
            )

    entity_ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM entity").fetchall()}
    next_seq = 1
    for row in conn.execute("SELECT id FROM exposure WHERE id LIKE 'EXP-%'").fetchall():
        suffix = row["id"].split("-")[-1]
        if suffix.isdigit():
            next_seq = max(next_seq, int(suffix) + 1)

    from . import batches

    created = updated = 0
    restores: list[dict] = []
    deletes: list[dict] = []
    for row in rows:
        existing = conn.execute("SELECT * FROM exposure WHERE ref = ?", (row["ref"],)).fetchone()
        if existing:
            restores.append({"table": "exposure", "row": dict(existing)})
        display = json.loads(existing["display_json"] or "{}") if existing else {}
        display.update({
            "desc": row["description"],
            "pair": row["pair"] or (f"{row['currency']}/CNY" if row["risk"] == "fx" else row["description"]),
            "amountLabel": f"{row['amount']:,.0f} {row['unit']}" if row["unit"] else f"{row['currency']} {row['amount']:,.2f}",
            "direction": row["direction"],
        })
        payload = json.dumps(display, ensure_ascii=False)

        if existing:
            conn.execute(
                """UPDATE exposure
                   SET entity_id = ?, description = ?, kind = ?, risk = ?, currency = ?,
                       notional = ?, maturity = ?, is_probable = ?, display_json = ?
                   WHERE id = ?""",
                (entity_ids[row["entity"]], row["description"], row["kind"], row["risk"],
                 row["currency"], str(row["amount"]), row["maturity"].isoformat(), row["is_probable"],
                 payload, existing["id"]),
            )
            updated += 1
        else:
            exp_id = f"EXP-2026-{next_seq:03d}"
            deletes.append({"table": "exposure", "id": exp_id})
            next_seq += 1
            conn.execute(
                """INSERT INTO exposure
                   (id, entity_id, ref, description, kind, risk, currency, notional, maturity,
                    is_probable, hedged_pct, status, display_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'open', ?)""",
                (exp_id, entity_ids[row["entity"]], row["ref"], row["description"], row["kind"],
                 row["risk"], row["currency"], str(row["amount"]), row["maturity"].isoformat(),
                 row["is_probable"], payload),
            )
            created += 1

    batch_id = batches.record(conn, "exposure", user,
                              {"created": created, "updated": updated},
                              deletes, restores)
    add_audit(conn, user["name"], "导入敞口", "EXPOSURE",
              f"新增 {created}，更新 {updated}，共 {len(rows)} 行，批次 {batch_id}")
    conn.commit()
    return {"created": created, "updated": updated, "total": len(rows), "batchId": batch_id}


VALUATION_HEADER = ["关系编号", "估值日", "工具公允价值变动", "被套期项目现值变动", "即期要素", "估值来源"]


def valuation_template_csv() -> str:
    return ",".join(VALUATION_HEADER) + "\n"


def parse_valuation_csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValueError("估值文件为空或缺少表头")
    fields = [f.strip() for f in reader.fieldnames]
    missing = [h for h in VALUATION_HEADER if h not in fields]
    if missing:
        raise ValueError("缺少列：" + "、".join(missing))

    rows, errors = [], []
    for line_no, raw in enumerate(reader, start=2):
        if not any((v or "").strip() for v in raw.values()):
            continue

        def get(key):
            return (raw.get(key) or "").strip()

        relation_id = get("关系编号")
        source = get("估值来源")
        if not relation_id:
            errors.append(f"第 {line_no} 行缺少关系编号")
            continue
        if not source:
            errors.append(f"第 {line_no} 行缺少估值来源")
            continue

        try:
            as_of = date.fromisoformat(get("估值日"))
            instrument_fv = money(get("工具公允价值变动"))
            hedged_pv = money(get("被套期项目现值变动"))
            spot = money(get("即期要素")) if get("即期要素") else None
        except Exception:
            errors.append(f"第 {line_no} 行日期或金额格式错误")
            continue

        rows.append({
            "relation_id": relation_id,
            "as_of": as_of,
            "instrument_fv": instrument_fv,
            "hedged_pv": hedged_pv,
            "spot": spot,
            "source": source,
        })

    if errors:
        raise ValueError("；".join(errors))
    if not rows:
        raise ValueError("估值文件没有数据行")
    return rows


def import_valuations(conn: sqlite3.Connection, rows: list[dict], user: dict) -> dict:
    from . import batches

    known = {r["id"] for r in conn.execute("SELECT id FROM hedge_relation").fetchall()}
    missing = {r["relation_id"] for r in rows} - known
    if missing:
        raise ValueError("关系不存在：" + "、".join(sorted(missing)))
    blocked_periods = sorted({row["as_of"].strftime("%Y-%m") for row in rows
                              if _period_closed(conn, row["as_of"].strftime("%Y-%m"))})
    if blocked_periods:
        raise ValueError("期间已关账，不能导入或修改估值：" + "、".join(blocked_periods))

    created = updated = 0
    restores: list[dict] = []
    deletes: list[dict] = []
    for row in rows:
        existing = conn.execute(
            "SELECT * FROM valuation WHERE relation_id = ? AND as_of = ? AND source = ?",
            (row["relation_id"], row["as_of"].isoformat(), row["source"]),
        ).fetchone()
        vid = f"V-{row['relation_id']}-{row['as_of'].strftime('%Y%m%d')}-{row['source']}"
        conn.execute(
            """INSERT INTO valuation
               (id, relation_id, as_of, instrument_fv, hedged_pv, spot_component, source, is_primary)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)
               ON CONFLICT(relation_id, as_of, source) DO UPDATE SET
                 instrument_fv = excluded.instrument_fv,
                 hedged_pv = excluded.hedged_pv,
                 spot_component = excluded.spot_component""",
            (vid, row["relation_id"], row["as_of"].isoformat(), str(row["instrument_fv"]),
             str(row["hedged_pv"]), str(row["spot"]) if row["spot"] is not None else None, row["source"]),
        )
        if existing:
            restores.append({"table": "valuation", "row": dict(existing)})
            updated += 1
        else:
            deletes.append({"table": "valuation", "id": vid})
            created += 1

    batch_id = batches.record(conn, "valuation", user,
                              {"created": created, "updated": updated},
                              deletes, restores)
    add_audit(conn, user["name"], "导入估值", "VALUATION",
              f"新增 {created}，更新 {updated}，共 {len(rows)} 行，批次 {batch_id}")
    conn.commit()
    return {"created": created, "updated": updated, "total": len(rows), "batchId": batch_id}


def adopt_valuation(conn: sqlite3.Connection, relation_id: str, source: str, as_of: str,
                    user: dict) -> dict:
    row = conn.execute(
        "SELECT * FROM valuation WHERE relation_id = ? AND source = ? AND as_of = ?",
        (relation_id, source, as_of),
    ).fetchone()
    if row is None:
        raise ValueError("找不到该来源和日期的估值")
    current = conn.execute(
        "SELECT as_of FROM valuation WHERE relation_id = ? AND is_primary = 1 ORDER BY as_of DESC LIMIT 1",
        (relation_id,),
    ).fetchone()
    for locked_date in ([current["as_of"]] if current else []) + [row["as_of"]]:
        if _period_closed(conn, str(locked_date)[:7]):
            raise ValueError("期间已关账，不能采用或切换这项估值：" + str(locked_date)[:7])
    conn.execute("UPDATE valuation SET is_primary = 0 WHERE relation_id = ?", (relation_id,))
    conn.execute("UPDATE valuation SET is_primary = 1 WHERE id = ?", (row["id"],))
    add_audit(conn, user["name"], "采用外部估值", relation_id,
              f"来源 {source}，估值日 {as_of}，工具 {row['instrument_fv']}，项目 {row['hedged_pv']}")
    conn.commit()
    return get_relation(conn, relation_id)


def reconcile_valuations(conn: sqlite3.Connection, period: str | None = None,
                         user: dict | None = None) -> dict:
    if period is None:
        meta = db.app_meta(conn, "meta") or {}
        period = (meta.get("asOf") or "")[:7]

    imported = conn.execute(
        """SELECT * FROM valuation
           WHERE is_primary = 0 AND as_of LIKE ?
           ORDER BY relation_id, as_of, source""",
        (f"{period}%",),
    ).fetchall()
    scope = _scope_for(conn, user)
    if scope:
        allowed = {r["id"] for r in conn.execute(
            f"SELECT id FROM hedge_relation WHERE entity_id IN ({','.join('?' for _ in scope)})",
            tuple(sorted(scope)),
        ).fetchall()}
        imported = [item for item in imported if item["relation_id"] in allowed]

    try:
        mkt = market(conn)
    except ValueError:
        mkt = None

    rows = []
    for item in imported:
        relation = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (item["relation_id"],)).fetchone()
        if relation is None:
            continue
        rel = _load_relation(relation)
        system_fv = system_pv = None
        status = "unsupported"
        if mkt is not None:
            try:
                system_fv, system_pv = price_revalue(rel, mkt)
                status = "matched"
            except ValueError:
                status = "unsupported"

        diff_fv = money(Decimal(str(item["instrument_fv"])) - system_fv) if system_fv is not None else None
        diff_pv = money(Decimal(str(item["hedged_pv"])) - system_pv) if system_pv is not None else None
        if diff_fv is not None and (abs(diff_fv) > Decimal("0.01") or abs(diff_pv) > Decimal("0.01")):
            status = "diff"

        rows.append({
            "relation_id": item["relation_id"],
            "as_of": item["as_of"],
            "source": item["source"],
            "imported_fv": float(item["instrument_fv"]),
            "imported_pv": float(item["hedged_pv"]),
            "system_fv": float(system_fv) if system_fv is not None else None,
            "system_pv": float(system_pv) if system_pv is not None else None,
            "diff_fv": float(diff_fv) if diff_fv is not None else None,
            "diff_pv": float(diff_pv) if diff_pv is not None else None,
            "status": status,
        })

    return {
        "period": period,
        "imported": bool(rows),
        "rows": rows,
        "summary": {
            "rows": len(rows),
            "matched": sum(1 for r in rows if r["status"] == "matched"),
            "diff": sum(1 for r in rows if r["status"] == "diff"),
            "unsupported": sum(1 for r in rows if r["status"] == "unsupported"),
        },
        "balanced": bool(rows) and all(r["status"] == "matched" for r in rows),
    }


GL_HEADER = ["期间", "科目编码", "科目名称", "期初余额", "本期借方", "本期贷方", "期末余额"]
GL_ROLES = ["derivative", "oci_cash_flow", "oci_cost", "oci_ni", "pl_ineffective", "pl_fv", "inventory", "pl_reclass"]


def gl_template_csv() -> str:
    return ",".join(GL_HEADER) + "\n"


def parse_gl_csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValueError("总账文件为空或缺少表头")
    fields = [f.strip() for f in reader.fieldnames]
    missing = [h for h in GL_HEADER if h not in fields]
    if missing:
        raise ValueError("缺少列：" + "、".join(missing))

    rows = []
    for line_no, raw in enumerate(reader, start=2):
        if not any((v or "").strip() for v in raw.values()):
            continue
        try:
            rows.append({
                "period": (raw["期间"] or "").strip(),
                "code": (raw["科目编码"] or "").strip(),
                "name": (raw["科目名称"] or "").strip(),
                "opening": money(raw["期初余额"] or 0),
                "debit": money(raw["本期借方"] or 0),
                "credit": money(raw["本期贷方"] or 0),
                "closing": money(raw["期末余额"] or 0),
            })
        except Exception as exc:
            raise ValueError(f"第 {line_no} 行金额格式错误：{exc}") from exc
    if not rows:
        raise ValueError("总账文件没有数据行")
    return rows


def import_gl(conn: sqlite3.Connection, period: str, rows: list[dict], user: dict) -> dict:
    from . import batches

    if not period:
        raise ValueError("缺少期间")
    old_rows = conn.execute("SELECT * FROM gl_balance WHERE period = ?", (period,)).fetchall()
    restores = [{"table": "gl_balance", "row": dict(r)} for r in old_rows]
    conn.execute("DELETE FROM gl_balance WHERE period = ?", (period,))
    for idx, row in enumerate(rows, start=1):
        conn.execute(
            """INSERT INTO gl_balance
               (id, period, account_code, account_name, opening_cents, debit_cents, credit_cents, closing_cents)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (f"GL-{period}-{idx}", period, row["code"], row["name"],
             _cents(row["opening"]), _cents(row["debit"]), _cents(row["credit"]), _cents(row["closing"])),
        )
    deletes = [{"table": "gl_balance", "id": f"GL-{period}-{i}"} for i in range(1, len(rows) + 1)]
    batch_id = batches.record(conn, "gl", user, {"period": period, "rows": len(rows)},
                              deletes, restores)
    add_audit(conn, user["name"], "导入总账", period, f"{len(rows)} 个科目，批次 {batch_id}")
    conn.commit()
    result = reconcile_gl(conn, period)
    result["batchId"] = batch_id
    return result


def _system_balances(conn: sqlite3.Connection, period: str) -> dict[str, dict]:
    rows = conn.execute(
        """SELECT l.account_name, SUM(l.debit) AS debit, SUM(l.credit) AS credit
           FROM journal_entry e JOIN journal_line l ON l.entry_id = e.id
           WHERE e.period = ? AND e.status IN ('reviewed','posted')
           GROUP BY l.account_name""",
        (period,),
    ).fetchall()
    return {r["account_name"]: {"debit": Decimal(str(r["debit"] or 0)), "credit": Decimal(str(r["credit"] or 0))} for r in rows}


def reconcile_gl(conn: sqlite3.Connection, period: str | None = None) -> dict:
    if period is None:
        meta = db.app_meta(conn, "meta") or {}
        period = (meta.get("asOf") or "")[:7]
    gl_rows = conn.execute("SELECT * FROM gl_balance WHERE period = ?", (period,)).fetchall()
    imported = bool(gl_rows)
    system = _system_balances(conn, period)
    accounts = load_accounts()

    gl_by_name = {r["account_name"]: r for r in gl_rows}
    gl_by_code = {r["account_code"]: r for r in gl_rows if r["account_code"]}
    rows = []
    for role in GL_ROLES:
        acc = accounts[role]
        movement = system.get(acc.name)
        if movement is None and not any(
            r["account_name"] == acc.name or (acc.code and r["account_code"] == acc.code) for r in gl_rows
        ):
            continue

        gl = None
        if acc.code and acc.code in gl_by_code:
            gl = gl_by_code[acc.code]
        elif acc.name in gl_by_name:
            gl = gl_by_name[acc.name]

        debit = movement["debit"] if movement else Decimal("0")
        credit = movement["credit"] if movement else Decimal("0")
        net = debit - credit

        if gl is None:
            rows.append({
                "role": role, "account": acc.name, "code": acc.code,
                "system_debit": float(debit), "system_credit": float(credit),
                "gl_opening": 0.0, "gl_closing": 0.0,
                "expected_closing": float(net), "diff": None,
                "status": "missing_gl", "code_missing": not bool(acc.code),
            })
            continue

        opening = _yuan(gl["opening_cents"])
        expected = money(opening + net)
        closing = _yuan(gl["closing_cents"])
        diff = money(closing - expected)
        status = "matched" if abs(diff) <= Decimal("0.01") else "diff"
        rows.append({
            "role": role, "account": acc.name, "code": acc.code,
            "system_debit": float(debit), "system_credit": float(credit),
            "gl_opening": float(opening), "gl_closing": float(closing),
            "expected_closing": float(expected), "diff": float(diff),
            "status": status, "code_missing": not bool(acc.code),
        })

    diffs = [r for r in rows if r["status"] in ("diff", "missing_gl")]
    return {
        "period": period,
        "imported": imported,
        "rows": rows,
        "summary": {
            "accounts": len(rows),
            "matched": sum(1 for r in rows if r["status"] == "matched"),
            "diff": sum(1 for r in rows if r["status"] == "diff"),
            "missing": sum(1 for r in rows if r["status"] == "missing_gl"),
        },
        "balanced": imported and not diffs,
    }


def _gl_difference_text(report: dict) -> str:
    """人可读的月度总账异常摘要。"""
    parts = []
    for row in report.get("rows", []):
        if row["status"] == "diff":
            parts.append(f"{row['account']}（差异 {row['diff']:+,.2f}）")
        elif row["status"] == "missing_gl":
            parts.append(f"{row['account']}（缺少总账）")
    return f"{report['period']}：" + ("、".join(parts) if parts else "已导入但不平衡")


def reconcile_gl_months(conn: sqlite3.Connection, months: list[str]) -> dict:
    """按报告覆盖月份逐月核对，任何已导入但不平的月份都进入 unbalanced。"""
    reports = [reconcile_gl(conn, month) for month in months]
    imported = [r for r in reports if r["imported"]]
    unbalanced = [r for r in imported if not r["balanced"]]
    missing = [r for r in reports if not r["imported"]]
    return {
        "months": reports,
        "importedPeriods": [r["period"] for r in imported],
        "missingPeriods": [r["period"] for r in missing],
        "unbalanced": [
            {"period": r["period"], "summary": r["summary"], "text": _gl_difference_text(r)}
            for r in unbalanced
        ],
        "allImported": bool(reports) and not missing,
        "balanced": bool(reports) and not unbalanced,
    }


def _active_rows(conn: sqlite3.Connection, entity_ids: set[str] | None = None) -> list[sqlite3.Row]:
    if entity_ids:
        placeholders = ",".join("?" for _ in entity_ids)
        return conn.execute(
            f"""SELECT * FROM hedge_relation
                WHERE status IN ('active','warning','rebalancing')
                  AND entity_id IN ({placeholders}) ORDER BY id""",
            tuple(sorted(entity_ids)),
        ).fetchall()
    return conn.execute(
        "SELECT * FROM hedge_relation WHERE status IN ('active','warning','rebalancing') ORDER BY id"
    ).fetchall()


WEAK_RATINGS = {"BBB", "BB", "B", "CCC", "CC", "C", "D"}


def inbox(conn: sqlite3.Connection, user: dict) -> dict:
    meta = db.app_meta(conn, "meta") or {}
    window = reporting_window(conn)
    period = window["period"]
    start = window["start"]
    end = window["end"]
    start_month = window["startMonth"]
    end_month = window["endMonth"]
    role = user["role"]
    scope = _scope_for(conn, user)
    active = _active_rows(conn, scope)
    items = []

    def add(kind, code, relation_id, title, detail):
        items.append({
            "id": f"{kind}-{relation_id}-{code}",
            "kind": kind,
            "code": code,
            "relationId": relation_id,
            "title": title,
            "detail": detail,
        })

    if role in ("reviewer", "admin"):
        for row in active:
            if row["doc_status"] != "reviewed":
                add("review", "document", row["id"], "文档待复核", "指定备忘录未复核")
            entries = conn.execute(
                "SELECT status FROM journal_entry WHERE relation_id = ? AND entry_date BETWEEN ? AND ? AND entry_type = 'period'",
                (row["id"], start, end),
            ).fetchall()
            if any(e["status"] == "draft" for e in entries):
                add("review", "entries", row["id"], "凭证待复核", "本期凭证仍是草稿")
        for row in conn.execute("SELECT * FROM hedge_relation WHERE status = 'pending' ORDER BY id").fetchall():
            add("review", "relation", row["id"], "关系待审批", "新建关系等待复核")

    if role in ("accountant", "admin"):
        for row in active:
            test = conn.execute(
                "SELECT 1 FROM effectiveness_test WHERE relation_id = ? AND test_date >= ? AND test_date <= ? LIMIT 1",
                (row["id"], start, end),
            ).fetchone()
            if test is None:
                add("data", "test", row["id"], "本期未测试", "缺少有效性测试")
            entries = conn.execute(
                "SELECT 1 FROM journal_entry WHERE relation_id = ? AND entry_date BETWEEN ? AND ? AND entry_type = 'period'",
                (row["id"], start, end),
            ).fetchone()
            if entries is None:
                add("data", "entries", row["id"], "缺少凭证", "本期尚未生成凭证")
            if row["type"] == "cash_flow" and not conn.execute(
                "SELECT 1 FROM reserve_ledger r WHERE r.relation_id = ? AND EXISTS ("
                "SELECT 1 FROM journal_entry j WHERE j.relation_id = r.relation_id "
                "AND j.period = r.period AND j.entry_type = 'period' "
                "AND j.entry_date BETWEEN ? AND ?)",
                (row["id"], start, end),
            ).fetchone():
                add("data", "reserve", row["id"], "缺少台账", "现金流量套期未写储备台账")

    return {
        "role": role,
        "period": period,
        "periodLabel": window["label"],
        "items": items,
        "summary": {
            "total": len(items),
            "review": sum(1 for i in items if i["kind"] == "review"),
            "data": sum(1 for i in items if i["kind"] == "data"),
        },
    }


def relation_memory(conn: sqlite3.Connection, relation_id: str) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)

    logs = conn.execute(
        """SELECT created_at, actor, action, detail FROM audit_log
           WHERE object_id = ? ORDER BY created_at DESC, id DESC LIMIT 20""",
        (relation_id,),
    ).fetchall()
    events = [
        {"at": log["created_at"], "actor": log["actor"], "action": log["action"], "detail": log["detail"] or ""}
        for log in logs
    ]

    stats = {
        "version": row["version"],
        "approvals": conn.execute("SELECT COUNT(*) FROM approval WHERE object_id = ?", (relation_id,)).fetchone()[0],
        "tests": conn.execute("SELECT COUNT(*) FROM effectiveness_test WHERE relation_id = ?", (relation_id,)).fetchone()[0],
        "entries": conn.execute("SELECT COUNT(*) FROM journal_entry WHERE relation_id = ?", (relation_id,)).fetchone()[0],
    }
    last = events[0]["action"] if events else None
    return {"relationId": relation_id, "stats": stats, "lastAction": last, "events": events}


def _diagnose(conn, row, rel, val, m, eff) -> dict:
    period = _period_of(val)
    start = f"{period}-01"
    causes = []

    recommendation_map = {
        "ratio": "rebalance", "offset": "rebalance_or_terminate", "ineffective": "rebalance",
        "expired": "terminate", "expiry": "terminate", "credit": "terminate",
        "document": "review_document", "test": "run_test", "market": "refresh_market",
    }

    def add(code, label, severity, detail, action):
        causes.append({"code": code, "label": label, "severity": severity,
                       "detail": detail, "action": action,
                       "recommendation": recommendation_map.get(code, "review")})

    if not (rel.rebalancing_floor <= rel.ratio <= rel.rebalancing_cap):
        add("ratio", "套期比率失衡", "high",
            f"比率 {rel.ratio}，内控区间 {rel.rebalancing_floor}–{rel.rebalancing_cap}",
            "再平衡：补足或缩减套期工具")

    if eff.offset < Decimal("0.80"):
        add("offset", "抵销比率偏低", "medium",
            f"抵销比率 {eff.offset:.2%}，低于 80% 监控线",
            "检查基差、期限和数量匹配")

    base = abs(m.instrument_pnl) or Decimal("1")
    ineffective_ratio = abs(m.ineffective_pnl) / base
    if abs(m.ineffective_pnl) > Decimal("50000") or ineffective_ratio > Decimal("0.05"):
        add("ineffective", "无效部分偏大", "medium",
            f"本期无效部分 {m.ineffective_pnl:,.2f}，占工具变动 {ineffective_ratio:.2%}",
            "分析无效来源，评估再平衡或终止")

    if row["doc_status"] != "reviewed":
        add("document", "指定备忘录待复核", "medium",
            "文档状态不是已复核", "由复核人复核文档")

    test = conn.execute(
        "SELECT 1 FROM effectiveness_test WHERE relation_id = ? AND test_date >= ? LIMIT 1",
        (row["id"], start),
    ).fetchone()
    if test is None:
        add("test", "本期未做有效性测试", "medium",
            f"{period} 没有测试记录", "运行有效性测试")

    days = (rel.instrument.end - val.as_of).days
    if days < 0:
        add("expired", "工具已过到期日", "high",
            f"到期日 {rel.instrument.end}，估值日 {val.as_of}", "确认展期或终止")
    elif days <= 30:
        add("expiry", "工具临近到期", "medium",
            f"距到期还有 {days} 天", "确认收款或付款计划，评估展期")

    if rel.credit_dominant:
        add("credit", "信用风险占主导", "high",
            "对手方信用风险已影响工具价值", "终止套期并评估对手方")
    elif (rel.instrument.credit_rating or "").upper() in WEAK_RATINGS:
        add("credit", "对手方评级偏低", "medium",
            f"对手方评级 {rel.instrument.credit_rating}", "评估对手方信用，必要时更换")

    market = conn.execute("SELECT MAX(as_of) AS as_of FROM market_data").fetchone()
    if market is None or not market["as_of"] or market["as_of"] < start:
        add("market", "行情未更新到本期", "low",
            f"最新行情 {market['as_of'] if market else '无'}", "刷新行情后重估")

    order = {"high": 0, "medium": 1, "low": 2}
    causes.sort(key=lambda c: order.get(c["severity"], 3))
    return {
        "relationId": row["id"],
        "causes": causes,
        "summary": {
            "total": len(causes),
            "high": sum(1 for c in causes if c["severity"] == "high"),
            "medium": sum(1 for c in causes if c["severity"] == "medium"),
            "low": sum(1 for c in causes if c["severity"] == "low"),
        },
    }


def diagnose_relation(conn: sqlite3.Connection, relation_id: str) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    rel = _load_relation(row)
    val = _load_valuation(conn, relation_id)
    m = measure(rel, val)
    eff = assess_effectiveness(rel, val)
    return _diagnose(conn, row, rel, val, m, eff)


def set_exposure_counterparty(conn: sqlite3.Connection, exposure_id: str, payload: dict, user: dict) -> dict:
    from . import audit

    row = conn.execute("SELECT * FROM exposure WHERE id = ?", (exposure_id,)).fetchone()
    if row is None:
        raise KeyError(exposure_id)
    counterparty = payload.get("counterpartyEntityId") or None
    if counterparty == row["entity_id"]:
        raise ValueError("内部交易对手不能是敞口所属主体本身")
    if counterparty and conn.execute("SELECT 1 FROM entity WHERE id = ?", (counterparty,)).fetchone() is None:
        raise ValueError(f"主体不存在：{counterparty}")
    conn.execute("UPDATE exposure SET counterparty_entity_id = ? WHERE id = ?", (counterparty, exposure_id))
    audit.append(conn, user["name"], "设置内部交易对手", "exposure", exposure_id, f"{counterparty or '非内部'}")
    conn.commit()
    return {"id": exposure_id, "counterpartyEntityId": counterparty}


def fx_rate(conn: sqlite3.Connection, currency: str) -> float:
    """功能货币到集团报告货币 CNY 的即期折算率。"""
    currency = (currency or "CNY").upper()
    if currency == "CNY":
        return 1.0
    row = conn.execute(
        "SELECT value FROM market_data WHERE kind = 'fx_spot' AND key = ?",
        (f"{currency}/CNY",),
    ).fetchone()
    if row is None:
        raise ValueError(f"缺少 {currency}/CNY 即期汇率，无法折算合并金额")
    return float(row["value"])


def consolidation(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    meta = db.app_meta(conn, "meta") or {}
    period = (meta.get("asOf") or "")[:7]

    scope = _scope_for(conn, user)
    if scope:
        placeholders = ",".join("?" for _ in scope)
        entities = conn.execute(
            f"SELECT id, name, functional_currency FROM entity WHERE id IN ({placeholders}) ORDER BY id", tuple(sorted(scope))
        ).fetchall()
    else:
        entities = conn.execute("SELECT id, name, functional_currency FROM entity ORDER BY id").fetchall()
    agg = {
        e["id"]: {"id": e["id"], "name": e["name"], "currency": e["functional_currency"],
                  "relations": 0, "active": 0, "reserve": 0.0, "ineffective": 0.0,
                  "localReserve": 0.0, "localIneffective": 0.0,
                  "exposureCount": 0, "exposureAmount": 0.0, "localExposureAmount": 0.0}
        for e in entities
    }

    for row in conn.execute("SELECT * FROM hedge_relation").fetchall():
        item = agg.get(row["entity_id"])
        if item is None:
            continue
        rel = _load_relation(row)
        val = _load_valuation(conn, row["id"])
        m = measure(rel, val)
        item["relations"] += 1
        if row["status"] in ("active", "warning", "rebalancing"):
            item["active"] += 1
        if rel.type.value in ("cash_flow", "net_investment"):
            item["localReserve"] += float(reserve_balance(conn, row["id"], period, m.deferred_oci))
        item["localIneffective"] += float(m.ineffective_pnl)

    for row in conn.execute(
        "SELECT entity_id, COUNT(*) AS c, COALESCE(SUM(notional), 0) AS s FROM exposure GROUP BY entity_id"
    ).fetchall():
        item = agg.get(row["entity_id"])
        if item:
            item["exposureCount"] = int(row["c"])
            item["localExposureAmount"] = float(row["s"])

    result = list(agg.values())
    hierarchy = entity_hierarchy(conn)
    hierarchy_rows = {h["id"]: h for h in hierarchy.get("rows", [])}
    for item in result:
        h = hierarchy_rows.get(item["id"]) or {}
        item["parentId"] = h.get("parentId")
        item["rootId"] = h.get("rootId")
        item["rootName"] = h.get("rootName")
        item["level"] = h.get("level", 0)
        rate = fx_rate(conn, item["currency"])
        item["fxRate"] = rate
        item["reserve"] = round(item["localReserve"] * rate, 2)
        item["ineffective"] = round(item["localIneffective"] * rate, 2)
        item["exposureAmount"] = round(item["localExposureAmount"] * rate, 2)
    eliminations = [{
        "id": r["id"], "period": r["period"], "fromEntityId": r["from_entity_id"],
        "toEntityId": r["to_entity_id"], "effect": r["effect"], "amount": float(r["amount"]),
        "currency": r["currency"], "reference": r["reference"] or "", "note": r["note"] or "",
        "createdBy": r["created_by"], "createdAt": r["created_at"],
    } for r in conn.execute(
        "SELECT * FROM consolidation_elimination WHERE period = ? ORDER BY created_at DESC, id DESC", (period,)
    ).fetchall()]
    for e in eliminations:
        e["groupAmount"] = round(e["amount"] * fx_rate(conn, e.get("currency") or "CNY"), 2)
    eliminated_refs = [e["reference"] for e in eliminations if e.get("reference")]
    internal = []
    for exp in conn.execute(
        "SELECT * FROM exposure WHERE counterparty_entity_id IS NOT NULL ORDER BY id"
    ).fetchall():
        if exp["entity_id"] not in agg or exp["counterparty_entity_id"] not in agg:
            continue
        if any(exp["ref"] in ref for ref in eliminated_refs):
            continue
        internal.append(exp)

    def same_deal(a, b) -> bool:
        return (
            a["entity_id"] == b["counterparty_entity_id"]
            and a["counterparty_entity_id"] == b["entity_id"]
            and a["currency"] == b["currency"]
            and a["risk"] == b["risk"]
            and a["maturity"] == b["maturity"]
            and abs(float(a["notional"]) - float(b["notional"])) <= 0.01
        )

    def group_key(exp):
        return (min(exp["entity_id"], exp["counterparty_entity_id"]),
                max(exp["entity_id"], exp["counterparty_entity_id"]),
                exp["currency"], exp["risk"], exp["maturity"])

    def relationship(a, b):
        if a == b:
            return "同一主体"
        ancestors = {}
        for eid in (a, b):
            chain = []
            cursor = eid
            while cursor and cursor not in chain:
                chain.append(cursor)
                parent = conn.execute("SELECT parent_id FROM entity WHERE id = ?", (cursor,)).fetchone()
                cursor = parent["parent_id"] if parent else None
            ancestors[eid] = chain
        if a in ancestors[b] or b in ancestors[a]:
            return "母子公司"
        if hierarchy_rows.get(a, {}).get("rootId") and hierarchy_rows.get(a, {}).get("rootId") == hierarchy_rows.get(b, {}).get("rootId"):
            return "同一集团"
        return "未建立层级关系"

    def make_suggestion(exp, matched=None, mismatch=0.0):
        members = matched or [exp]
        refs = [e["ref"] for e in members]
        if len(members) > 1:
            left_total = sum(float(e["notional"]) for e in members if e["entity_id"] == exp["entity_id"])
            right_total = sum(float(e["notional"]) for e in members if e["entity_id"] != exp["entity_id"])
            return {
                "id": "SUG-GROUP-" + "-".join(refs), "period": period,
                "fromEntityId": exp["entity_id"], "toEntityId": exp["counterparty_entity_id"],
                "effect": "exposure", "amount": min(left_total, right_total),
                "reference": "+".join(refs), "note": "多笔合并匹配：" + " / ".join(e["description"] for e in members),
                "sourceExposureId": exp["id"], "matchedExposureIds": [e["id"] for e in members],
                "paired": not mismatch, "matchBasis": "多笔敞口合计匹配" if not mismatch else "双方合计金额不一致",
                "matchType": "group" if not mismatch else "mismatch",
                "mismatchAmount": round(mismatch, 2),
                "relationship": relationship(exp["entity_id"], exp["counterparty_entity_id"]),
            }
        return {
            "id": f"SUG-{exp['id']}", "period": period,
            "fromEntityId": exp["entity_id"], "toEntityId": exp["counterparty_entity_id"],
            "effect": "exposure", "amount": float(exp["notional"]),
            "reference": exp["ref"], "note": f"单边内部敞口：{exp['description']}",
            "sourceExposureId": exp["id"], "paired": False,
            "matchBasis": "未找到金额、币种、风险和到期日均相同的镜像敞口",
            "matchType": "single",
            "relationship": relationship(exp["entity_id"], exp["counterparty_entity_id"]),
        }

    used: set[str] = set()
    suggestions = []
    # 第一轮：一对一精确镜像
    for index, exp in enumerate(internal):
        if exp["id"] in used:
            continue
        match = next((other for other in internal[index + 1:]
                      if other["id"] not in used and same_deal(exp, other)), None)
        if match:
            used.update({exp["id"], match["id"]})
            suggestions.append(make_suggestion(exp, [exp, match]))

    # 第二轮：剩余敞口按主体对、币种、风险、到期日分组，支持多笔合计匹配
    groups: dict[tuple, list] = {}
    for exp in internal:
        if exp["id"] in used:
            continue
        groups.setdefault(group_key(exp), []).append(exp)
    for key, members in groups.items():
        left = [e for e in members if e["entity_id"] == key[0]]
        right = [e for e in members if e["entity_id"] == key[1]]
        if left and right:
            total_left = sum(float(e["notional"]) for e in left)
            total_right = sum(float(e["notional"]) for e in right)
            mismatch = abs(total_left - total_right)
            if len(left) == 1 and len(right) == 1:
                suggestions.append(make_suggestion(left[0], [left[0], right[0]], mismatch))
            else:
                suggestions.append(make_suggestion(left[0], members, mismatch))
            used.update(e["id"] for e in members)
        else:
            for exp in members:
                suggestions.append(make_suggestion(exp))
                used.add(exp["id"])

    entity_details = []
    internal_exposures = conn.execute(
        "SELECT * FROM exposure WHERE counterparty_entity_id IS NOT NULL ORDER BY id"
    ).fetchall()
    for entity in result:
        eid = entity["id"]
        details = []
        for e in eliminations:
            if e["fromEntityId"] == eid or e["toEntityId"] == eid:
                details.append({
                    **e, "direction": "outbound" if e["fromEntityId"] == eid else "inbound",
                })
        exposures = []
        for exp in internal_exposures:
            if exp["entity_id"] != eid and exp["counterparty_entity_id"] != eid:
                continue
            rate = entity["fxRate"] if exp["entity_id"] == eid else fx_rate(conn, exp["currency"])
            exposures.append({
                "id": exp["id"], "ref": exp["ref"], "description": exp["description"],
                "entityId": exp["entity_id"], "counterpartyEntityId": exp["counterparty_entity_id"],
                "currency": exp["currency"], "amount": float(exp["notional"]),
                "groupAmount": round(float(exp["notional"]) * (fx_rate(conn, exp["currency"]) if exp["currency"] != "CNY" else 1.0), 2),
            })
        entity_details.append({
            "entityId": eid, "entityName": entity["name"], "currency": entity["currency"],
            "fxRate": entity["fxRate"], "eliminations": details, "internalExposures": exposures,
            "totals": {"eliminationCount": len(details), "internalExposureCount": len(exposures),
                       "internalExposureAmount": round(sum(x["groupAmount"] for x in exposures), 2)},
        })
        gross = {
        "entities": len(result),
        "relations": sum(i["relations"] for i in result),
        "active": sum(i["active"] for i in result),
        "reserve": round(sum(i["reserve"] for i in result), 2),
        "ineffective": round(sum(i["ineffective"] for i in result), 2),
    }
    hierarchy_rules = []
    for h in hierarchy.get("rows", []):
        if not h.get("parentId"):
            continue
        pair_count = sum(1 for exp in internal_exposures
                         if {exp["entity_id"], exp["counterparty_entity_id"]} == {h["parentId"], h["id"]})
        hierarchy_rules.append({
            "id": f"RULE-{h['parentId']}-{h['id']}",
            "parentId": h["parentId"], "parentName": h.get("parentName", ""),
            "childId": h["id"], "childName": h["name"],
            "rule": "内部交易抵销",
            "internalExposureCount": pair_count,
            "note": "同一合并范围内母子公司内部交易按集团口径抵销",
        })

    eliminated_reserve = round(sum(e["groupAmount"] for e in eliminations if e["effect"] == "reserve"), 2)
    eliminated_exposure = round(sum(e["groupAmount"] for e in eliminations if e["effect"] == "exposure"), 2)
    net = dict(gross)
    net["reserve"] = round(gross["reserve"] - eliminated_reserve, 2)
    return {
        "period": period,
        "groupCurrency": "CNY",
        "entities": result,
        "summary": gross,
        "grossSummary": gross,
        "netSummary": net,
        "eliminations": eliminations,
        "eliminationSummary": {
            "count": len(eliminations),
            "reserve": eliminated_reserve,
            "exposure": eliminated_exposure,
        },
        "suggestions": suggestions,
        "suggestionSummary": {"count": len(suggestions), "paired": sum(1 for x in suggestions if x.get("paired")),
                              "mismatch": sum(1 for x in suggestions if x.get("matchType") == "mismatch"),
                              "exposure": round(sum(x["amount"] for x in suggestions), 2)},
        "entityDetails": entity_details,
        "hierarchy": hierarchy,
        "hierarchyRules": hierarchy_rules,
        "hierarchyRuleSummary": {"count": len(hierarchy_rules),
                                  "internalExposureCount": sum(r["internalExposureCount"] for r in hierarchy_rules)},
    }


def consolidation_entity_detail(conn: sqlite3.Connection, entity_id: str, user: dict | None = None) -> dict:
    data = consolidation(conn, user)
    for item in data.get("entityDetails", []):
        if item["entityId"] == entity_id:
            return item
    raise KeyError(entity_id)


def add_elimination(conn: sqlite3.Connection, payload: dict, user: dict) -> dict:
    from . import audit

    meta = db.app_meta(conn, "meta") or {}
    period = str(payload.get("period") or (meta.get("asOf") or "")[:7])
    from_id = str(payload.get("fromEntityId") or "").strip()
    to_id = str(payload.get("toEntityId") or "").strip()
    effect = str(payload.get("effect") or "none")
    if effect not in ("reserve", "exposure", "none"):
        raise ValueError("抵销类型只能是 reserve / exposure / none")
    if not from_id or not to_id:
        raise ValueError("请选择转出主体和转入主体")
    if from_id == to_id:
        raise ValueError("转出主体和转入主体不能相同")
    for entity_id in (from_id, to_id):
        if conn.execute("SELECT 1 FROM entity WHERE id = ?", (entity_id,)).fetchone() is None:
            raise ValueError(f"主体不存在：{entity_id}")
    try:
        amount = money(payload.get("amount"))
    except Exception as exc:
        raise ValueError("抵销金额不合法") from exc
    if amount <= 0:
        raise ValueError("抵销金额必须大于零")
    elimination_id = f"ELIM-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    conn.execute(
        """INSERT INTO consolidation_elimination
           (id, period, from_entity_id, to_entity_id, effect, amount, currency, reference, note, created_by)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (elimination_id, period, from_id, to_id, effect, str(amount),
         payload.get("currency") or "CNY", payload.get("reference") or "", payload.get("note") or "", user["name"]),
    )
    audit.append(conn, user["name"], "登记合并抵销", "consolidation", period,
                 f"{from_id} → {to_id}，{effect}，{amount}")
    conn.commit()
    return {"id": elimination_id, "period": period, "fromEntityId": from_id, "toEntityId": to_id,
            "effect": effect, "amount": float(amount)}


def accept_eliminations(conn: sqlite3.Connection, suggestion_ids: list[str], user: dict) -> dict:
    """批量采纳抵销建议；单条失败不影响其他建议。"""
    data = consolidation(conn, user)
    by_id = {s["id"]: s for s in data.get("suggestions", [])}
    if not suggestion_ids:
        suggestion_ids = [s["id"] for s in data.get("suggestions", []) if s.get("paired")]
    accepted, errors = [], []
    for suggestion_id in suggestion_ids:
        suggestion = by_id.get(suggestion_id)
        if suggestion is None:
            errors.append({"id": suggestion_id, "error": "建议不存在或已被采纳"})
            continue
        try:
            result = add_elimination(conn, {
                "period": suggestion.get("period"),
                "fromEntityId": suggestion.get("fromEntityId"),
                "toEntityId": suggestion.get("toEntityId"),
                "effect": suggestion.get("effect"),
                "amount": suggestion.get("amount"),
                "reference": suggestion.get("reference"),
                "note": suggestion.get("note"),
            }, user)
            accepted.append({"suggestionId": suggestion_id, "eliminationId": result["id"]})
        except Exception as exc:
            errors.append({"id": suggestion_id, "error": str(exc)})
    return {"accepted": accepted, "errors": errors,
            "summary": {"accepted": len(accepted), "failed": len(errors)}}


def accept_elimination(conn: sqlite3.Connection, suggestion_id: str, user: dict,
                        amount=None, note: str = "") -> dict:
    """人工确认单条抵销建议；金额可人工调整，用于金额不一致的例外处理。"""
    from . import audit

    data = consolidation(conn, user)
    suggestion = next((x for x in data.get("suggestions", []) if x["id"] == suggestion_id), None)
    if suggestion is None:
        raise ValueError("建议不存在或已被采纳")
    if amount is None:
        amount = suggestion.get("amount")
    try:
        adjusted = money(amount)
    except Exception as exc:
        raise ValueError("抵销金额不合法") from exc
    if adjusted <= 0:
        raise ValueError("抵销金额必须大于零")
    message = note or suggestion.get("note") or ""
    if suggestion.get("matchType") == "mismatch":
        message += "；人工调整金额，原差异 %.2f" % float(suggestion.get("mismatchAmount") or 0)
    result = add_elimination(conn, {
        "period": suggestion.get("period"), "fromEntityId": suggestion.get("fromEntityId"),
        "toEntityId": suggestion.get("toEntityId"), "effect": suggestion.get("effect"),
        "amount": adjusted, "reference": suggestion.get("reference"), "note": message,
    }, user)
    audit.append(conn, user["name"], "人工确认抵销建议", "consolidation", suggestion_id,
                 f"确认金额 {adjusted:,.2f}，原建议金额 {float(suggestion.get('amount', 0)):,.2f}")
    conn.commit()
    return {"suggestionId": suggestion_id, "eliminationId": result["id"], "amount": float(adjusted),
            "mismatchAmount": float(suggestion.get("mismatchAmount") or 0), "note": message}


def periods(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    meta = db.app_meta(conn, "meta") or {}
    current = (meta.get("asOf") or "")[:7]
    found = set()
    for table, column in (("valuation", "as_of"), ("journal_entry", "period"),
                           ("reserve_ledger", "period"), ("gl_balance", "period"),
                           ("period_close", "period")):
        for row in conn.execute(f"SELECT DISTINCT substr({column},1,7) AS period FROM {table}").fetchall():
            if row["period"]:
                found.add(str(row["period"])[:7])
    rows = []
    for period in sorted(found, reverse=True):
        close = conn.execute("SELECT * FROM period_close WHERE period = ?", (period,)).fetchone()
        rows.append({
            "period": period, "isCurrent": period == current,
            "status": close["status"] if close else "open",
            "closedBy": close["closed_by"] if close else None,
            "closedAt": close["closed_at"] if close else None,
            "note": close["note"] if close else None,
            "relations": conn.execute("SELECT COUNT(DISTINCT relation_id) FROM valuation WHERE substr(as_of,1,7) = ?", (period,)).fetchone()[0],
            "tests": conn.execute("SELECT COUNT(*) FROM effectiveness_test WHERE substr(test_date,1,7) = ?", (period,)).fetchone()[0],
            "entries": conn.execute("SELECT COUNT(*) FROM journal_entry WHERE period = ?", (period,)).fetchone()[0],
            "reserveRows": conn.execute("SELECT COUNT(*) FROM reserve_ledger WHERE period = ?", (period,)).fetchone()[0],
            "glAccounts": conn.execute("SELECT COUNT(*) FROM gl_balance WHERE period = ?", (period,)).fetchone()[0],
        })
    return {"current": current, "periods": rows,
            "summary": {"periods": len(rows), "closed": sum(1 for p in rows if p["status"] == "closed")}}


def reopen_period(conn: sqlite3.Connection, user: dict, reason: str = "") -> dict:
    window = reporting_window(conn)
    months = window_months(window)
    locked = [row["period"] for row in conn.execute(
        f"SELECT period FROM period_close WHERE status = 'closed' AND period IN ({','.join('?' for _ in months)})"
        if months else "SELECT 1 WHERE 0", tuple(months)
    ).fetchall()]
    if not locked:
        raise ValueError("当前期间未关账，无需重开")
    now = datetime.now().isoformat(timespec="seconds")
    for period in locked:
        conn.execute(
            """UPDATE period_close SET status = 'open', closed_by = NULL, closed_at = NULL, note = ?
               WHERE period = ? AND status = 'closed'""",
            (reason or "调整重开", period),
        )
        add_audit(conn, user["name"], "重开期间", period,
                  f"{reason or '调整重开'}（{now}）")
    _delete_period_snapshots_for_months(conn, locked)
    conn.commit()
    return closing_checklist(conn, user)


def data_quality(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    meta = db.app_meta(conn, "meta") or {}
    window = reporting_window(conn)
    period = window["period"]
    start = window["start"]
    end = window["end"]
    start_month = window["startMonth"]
    end_month = window["endMonth"]
    rows = _active_rows(conn, _scope_for(conn, user))
    total = len(rows)

    counts = {"valuation": 0, "effectiveness": 0, "document": 0, "entries": 0, "reserve": 0}
    issues = []
    issue_details = []
    issue_meta = {
        "估值": {"code": "VALUATION", "severity": "block", "owner": "accountant", "action": "导入或采用本期估值"},
        "有效性测试": {"code": "EFFECTIVENESS", "severity": "block", "owner": "accountant", "action": "运行有效性测试"},
        "备忘录": {"code": "DOCUMENT", "severity": "warn", "owner": "reviewer", "action": "复核指定备忘录或上传签字版"},
        "凭证": {"code": "ENTRIES", "severity": "block", "owner": "accountant", "action": "生成并复核凭证"},
        "储备台账": {"code": "RESERVE", "severity": "block", "owner": "accountant", "action": "生成储备台账"},
    }
    for row in rows:
        missing = []

        val = conn.execute(
            "SELECT as_of FROM valuation WHERE relation_id = ? AND is_primary = 1 ORDER BY as_of DESC LIMIT 1",
            (row["id"],),
        ).fetchone()
        if val is None or val["as_of"] < start or val["as_of"] > end:
            missing.append("估值")
        else:
            counts["valuation"] += 1

        test = conn.execute(
            "SELECT 1 FROM effectiveness_test WHERE relation_id = ? AND test_date >= ? AND test_date <= ? LIMIT 1",
            (row["id"], start, end),
        ).fetchone()
        if test is None:
            missing.append("有效性测试")
        else:
            counts["effectiveness"] += 1

        if row["doc_status"] != "reviewed":
            missing.append("备忘录")
        else:
            counts["document"] += 1

        entries = conn.execute(
            "SELECT status FROM journal_entry WHERE relation_id = ? AND entry_date BETWEEN ? AND ? AND entry_type = 'period'",
            (row["id"], start, end),
        ).fetchall()
        if not entries or any(e["status"] == "draft" for e in entries):
            missing.append("凭证")
        else:
            counts["entries"] += 1

        if row["type"] == "cash_flow" and not conn.execute(
            "SELECT 1 FROM reserve_ledger r WHERE r.relation_id = ? AND EXISTS ("
            "SELECT 1 FROM journal_entry j WHERE j.relation_id = r.relation_id "
            "AND j.period = r.period AND j.entry_type = 'period' "
            "AND j.entry_date BETWEEN ? AND ?)",
            (row["id"], start, end),
        ).fetchone():
            missing.append("储备台账")
        else:
            counts["reserve"] += 1

        if missing:
            issues.append({"relationId": row["id"], "name": row["name"], "missing": missing})
            for item in missing:
                meta = issue_meta.get(item, {"code": item, "severity": "warn", "owner": "accountant", "action": "补全数据"})
                issue_details.append({
                    "id": f"{row['id']}-{meta['code']}",
                    "relationId": row["id"], "relationName": row["name"],
                    "code": meta["code"], "label": item,
                    "severity": meta["severity"], "owner": meta["owner"],
                    "action": meta["action"], "status": "open", "period": period,
                })

    def metric(code, label, done, count):
        rate = round(done / count, 4) if count else 1.0
        level = "ok" if rate >= 1 else ("warn" if rate >= 0.8 else "bad")
        return {"code": code, "label": label, "done": done, "total": count, "rate": rate, "level": level}

    market = conn.execute("SELECT MAX(as_of) AS as_of FROM market_data").fetchone()
    market_ok = bool(market and market["as_of"] and market["as_of"] >= start)

    exp_total = conn.execute("SELECT COUNT(*) FROM exposure").fetchone()[0]
    exp_hedged = conn.execute("SELECT COUNT(*) FROM exposure WHERE hedged_pct > 0").fetchone()[0]

    metrics = [
        metric("valuation", "估值覆盖", counts["valuation"], total),
        metric("effectiveness", "测试覆盖", counts["effectiveness"], total),
        metric("document", "文档复核", counts["document"], total),
        metric("entries", "凭证复核", counts["entries"], total),
        metric("reserve", "台账完整", counts["reserve"], total),
        {
            "code": "exposure", "label": "敞口套保", "done": exp_hedged, "total": exp_total,
            "rate": round(exp_hedged / exp_total, 4) if exp_total else 1.0,
            "level": "ok" if exp_total and exp_hedged == exp_total else "warn",
        },
    ]

    gl = reconcile_gl(conn, period)
    gl_exceptions = []
    if not gl["imported"]:
        gl_exceptions.append({
            "id": f"GL-{period}-NOT-IMPORTED", "code": "GL_NOT_IMPORTED",
            "label": "总账未导入", "severity": "block", "owner": "accountant",
            "action": "导入本期总账 CSV 后进行对账", "status": "open", "period": period,
        })
    else:
        for row in gl["rows"]:
            if row["status"] == "matched":
                continue
            is_missing = row["status"] == "missing_gl"
            gl_exceptions.append({
                "id": f"GL-{period}-{row['role']}", "code": "GL_MISSING" if is_missing else "GL_DIFF",
                "label": f"总账{'缺少科目' if is_missing else '差异'}：{row['account']}",
                "severity": "block", "owner": "accountant",
                "action": "在期末关账中导入或核对该科目余额",
                "status": "open", "period": period,
                "account": row["account"], "diff": row["diff"],
            })

    scenario_alerts_list = []
    try:
        scenario_alerts_list = group_scenario_analysis(conn, {"code": "stress"}, user).get("alerts", [])
    except Exception:
        scenario_alerts_list = []

    return {
        "period": period,
        "periodLabel": window["label"],
        "metrics": metrics,
        "market": {**(market_meta(conn) if market else {"as_of": None, "source": "", "count": 0}), "ok": market_ok},
        "issues": issues,
        "issueDetails": sorted(issue_details, key=lambda x: (0 if x["severity"] == "block" else 1, x["relationId"], x["code"])),
        "gl": gl,
        "glExceptions": gl_exceptions,
        "scenarioAlerts": scenario_alerts_list,
        "summary": {
            "relations": total,
            "healthy": total - len(issues),
            "issues": len(issues),
            "exceptions": len(issue_details),
            "blocking": sum(1 for x in issue_details if x["severity"] == "block"),
            "warnings": sum(1 for x in issue_details if x["severity"] == "warn"),
            "glExceptions": len(gl_exceptions),
            "glBalanced": gl["balanced"],
            "scenarioAlerts": len(scenario_alerts_list),
        },
    }


def quality_exceptions(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    report = data_quality(conn, user)
    return {"period": report["period"], "summary": report["summary"], "exceptions": report["issueDetails"],
            "glExceptions": report["glExceptions"], "gl": report["gl"],
            "scenarioAlerts": report.get("scenarioAlerts", [])}


def closing_checklist(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    meta = db.app_meta(conn, "meta") or {}
    window = reporting_window(conn)
    period = window["period"]
    start = window["start"]
    end = window["end"]
    start_month = window["startMonth"]
    end_month = window["endMonth"]
    months = window_months(window)
    rows = _active_rows(conn, _scope_for(conn, user))

    # 1 估值
    missing_val, stale_val = [], []
    for row in rows:
        val = conn.execute(
            "SELECT as_of FROM valuation WHERE relation_id = ? AND is_primary = 1 ORDER BY as_of DESC LIMIT 1", (row["id"],)
        ).fetchone()
        if val is None:
            missing_val.append(row["id"])
        elif val["as_of"] < start or val["as_of"] > end:
            stale_val.append(row["id"])
    checks = [{
        "code": "valuation", "label": "估值数据", "level": "block",
        "passed": not missing_val and not stale_val,
        "detail": "全部关系有本期估值" if not (missing_val or stale_val)
        else f"缺少估值 {len(missing_val)} 个，估值过期 {len(stale_val)} 个",
        "relations": missing_val + stale_val,
    }]

    # 2 有效性测试
    missing_test = [row["id"] for row in rows if not conn.execute(
        "SELECT 1 FROM effectiveness_test WHERE relation_id = ? AND test_date >= ? AND test_date <= ? LIMIT 1",
        (row["id"], start, end)).fetchone()]
    checks.append({
        "code": "effectiveness", "label": "有效性测试", "level": "block",
        "passed": not missing_test,
        "detail": "全部关系已测试" if not missing_test else f"{len(missing_test)} 个关系本期未测试",
        "relations": missing_test,
    })

    # 3 指定文档
    pending_doc = [row["id"] for row in rows if row["doc_status"] != "reviewed"]
    checks.append({
        "code": "document", "label": "指定备忘录", "level": "block",
        "passed": not pending_doc,
        "detail": "全部已复核" if not pending_doc else f"{len(pending_doc)} 个关系文档待复核",
        "relations": pending_doc,
    })

    # 4 凭证
    missing_entry, draft_entry = [], []
    for row in rows:
        entries = conn.execute(
            "SELECT status FROM journal_entry WHERE relation_id = ? AND entry_date BETWEEN ? AND ? AND entry_type = 'period'",
            (row["id"], start, end)).fetchall()
        if not entries:
            missing_entry.append(row["id"])
        elif any(e["status"] == "draft" for e in entries):
            draft_entry.append(row["id"])
    checks.append({
        "code": "entries", "label": "会计凭证", "level": "block",
        "passed": not missing_entry and not draft_entry,
        "detail": "全部凭证已复核" if not (missing_entry or draft_entry)
        else f"未生成 {len(missing_entry)} 个，仍是草稿 {len(draft_entry)} 个",
        "relations": missing_entry + draft_entry,
    })

    # 5 储备台账
    ledger_missing = [row["id"] for row in rows if row["type"] == "cash_flow" and not conn.execute(
        "SELECT 1 FROM reserve_ledger r WHERE r.relation_id = ? AND EXISTS ("
        "SELECT 1 FROM journal_entry j WHERE j.relation_id = r.relation_id "
        "AND j.period = r.period AND j.entry_type = 'period' "
        "AND j.entry_date BETWEEN ? AND ?)",
        (row["id"], start, end)).fetchone()]
    checks.append({
        "code": "reserve", "label": "储备台账", "level": "block",
        "passed": not ledger_missing,
        "detail": "现金流量套期的台账齐全" if not ledger_missing else f"{len(ledger_missing)} 个关系缺少台账",
        "relations": ledger_missing,
    })

    # 7 总账对账：按关账将要锁定的同一组月份逐月核对，不能只看结束月。
    gl_months = reconcile_gl_months(conn, months)
    gl_month_meta = [{
        "period": r["period"], "imported": r["imported"], "balanced": r["balanced"],
        "summary": r["summary"], "rows": r["rows"],
    } for r in gl_months["months"]]
    if gl_months["unbalanced"]:
        detail = "；".join(item["text"] for item in gl_months["unbalanced"])
        if gl_months["missingPeriods"]:
            detail += "；未导入月份：" + "、".join(gl_months["missingPeriods"])
        checks.append({
            "code": "gl", "label": "总账对账", "level": "block", "passed": False,
            "detail": detail, "relations": [], "months": gl_month_meta,
        })
    elif not gl_months["importedPeriods"]:
        checks.append({
            "code": "gl", "label": "总账对账", "level": "warn", "passed": False,
            "detail": "未导入总账，跳过对账", "relations": [], "months": gl_month_meta,
        })
    elif gl_months["missingPeriods"]:
        checks.append({
            "code": "gl", "label": "总账对账", "level": "warn", "passed": False,
            "detail": "部分月份未导入总账：" + "、".join(gl_months["missingPeriods"]) + "；已导入月份一致",
            "relations": [], "months": gl_month_meta,
        })
    else:
        checks.append({
            "code": "gl", "label": "总账对账", "level": "block", "passed": True,
            "detail": "全部月份科目一致", "relations": [], "months": gl_month_meta,
        })

    # 6 行情
    market = conn.execute("SELECT MAX(as_of) AS as_of FROM market_data").fetchone()
    market_ok = bool(market and market["as_of"] and market["as_of"] >= start)
    checks.append({
        "code": "market", "label": "行情数据", "level": "warn",
        "passed": market_ok,
        "detail": f"最新行情 {market['as_of']}" if market_ok else "行情未更新到本期",
        "relations": [],
    })

    closed_rows = conn.execute(
        f"SELECT * FROM period_close WHERE status = 'closed' AND period IN ({','.join('?' for _ in months)})"
        if months else "SELECT 1 WHERE 0", tuple(months)
    ).fetchall()
    locked = sorted(row["period"] for row in closed_rows)
    all_locked = bool(months) and len(locked) == len(months)
    blocked = [c for c in checks if c["level"] == "block" and not c["passed"]]
    warned = [c for c in checks if c["level"] == "warn" and not c["passed"]]

    # 当前检查优先；历史锁定单独返回，避免“月已锁但当前区间有阻断”被误读为可以关账。
    if blocked:
        status = "blocked"
    elif all_locked:
        status = "closed"
    else:
        status = "ready"
    last_close = closed_rows[-1] if closed_rows else None

    return {
        "period": period,
        "periodLabel": window["label"],
        "periodStart": window["start"],
        "periodEnd": window["end"],
        "coveredMonths": months,
        "lockedPeriods": locked,
        "allLocked": all_locked,
        "rangeValid": is_full_month_window(window),
        "periodConfirmed": window.get("confirmed", True),
        "status": status,
        "checks": checks,
        "summary": {
            "passed": sum(1 for c in checks if c["passed"]),
            "blocked": len(blocked),
            "warned": len(warned),
            "total": len(checks),
        },
        "closedBy": last_close["closed_by"] if last_close else None,
        "closedAt": last_close["closed_at"] if last_close else None,
    }


def close_period(conn: sqlite3.Connection, user: dict) -> dict:
    if getattr(conn, "is_postgres", False):
        pass
    elif getattr(conn, "in_transaction", False):
        conn.commit()
    if not getattr(conn, "is_postgres", False):
        conn.execute("BEGIN IMMEDIATE")
    try:
        checklist = closing_checklist(conn)
        if checklist["status"] == "closed":
            raise ValueError("本期已关账")
        if not checklist.get("rangeValid"):
            raise ValueError("关账必须是完整的自然月区间（开始日为当月 1 日，结束日为月末）")
        if not checklist.get("periodConfirmed", True):
            raise ValueError("报告期间为估值日期推定的待确认区间，请管理员先在系统设置中确认")
        blocking = [c for c in checklist["checks"] if c["level"] == "block" and not c["passed"]]
        if blocking:
            raise ValueError("存在阻断项：" + "、".join(c["label"] for c in blocking))

        now = datetime.now().isoformat(timespec="seconds")
        locked = set(checklist.get("lockedPeriods") or [])
        months = checklist.get("coveredMonths") or []
        for period in months:
            if period in locked:
                continue
            conn.execute(
                """INSERT INTO period_close (period, status, closed_by, closed_at)
                   VALUES (?, 'closed', ?, ?)
                   ON CONFLICT(period) DO UPDATE SET
                     status = 'closed', closed_by = excluded.closed_by, closed_at = excluded.closed_at""",
                (period, user["username"], now),
            )
        add_audit(conn, user["name"], "期末关账", checklist["period"],
                  f"{checklist['periodLabel']} 期间已锁定（{len(months)} 个月）")
        # 保存本期导出结果；之后修改后续开放月份，再导出原期间仍读取这一份。
        snapshot = _build_audit_package(conn, "period", None)
        _save_period_snapshot(conn, reporting_window(conn), snapshot)
        conn.commit()
        return closing_checklist(conn)
    except Exception:
        conn.rollback()
        raise


def review_document(conn: sqlite3.Connection, relation_id: str, user: dict) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["doc_status"] == "reviewed":
        raise ValueError("文档已复核")
    conn.execute(
        "UPDATE hedge_relation SET doc_status = 'reviewed', doc_complete = 1, updated_at = datetime('now') WHERE id = ?",
        (relation_id,),
    )
    add_audit(conn, user["name"], "复核文档", relation_id, "指定备忘录复核通过")
    conn.commit()
    return get_relation(conn, relation_id)


def import_market_snapshot(conn: sqlite3.Connection, payload: dict, user: dict) -> dict:
    """导入一份任务内行情快照。

    日期必须落在当前报告期间，来源必填；快照按 (kind,key) 幂等覆盖，重复导入
    不产生重复行，也不会影响其它任务的账簿。
    """
    as_of = str(payload.get("asOf") or payload.get("as_of") or "").strip()[:10]
    source = str(payload.get("source") or "").strip()
    if not as_of:
        raise ValueError("行情快照缺少估值日")
    if not source:
        raise ValueError("行情快照缺少来源")
    try:
        d = date.fromisoformat(as_of)
    except ValueError as exc:
        raise ValueError("行情日期格式必须是 YYYY-MM-DD") from exc
    window = reporting_window(conn)
    if not (window["start"] <= d.isoformat() <= window["end"]):
        raise ValueError(f"行情日期 {d.isoformat()} 不在当前报告区间 {window['start']} 至 {window['end']}")
    values = payload.get("quotes") if isinstance(payload.get("quotes"), dict) else payload
    kinds = ("fx_spot", "fx_forward", "commodity", "rates")
    clean: list[tuple[str, str, str]] = []
    for kind in kinds:
        mapping = values.get(kind) or {}
        if not isinstance(mapping, dict):
            raise ValueError(f"{kind} 必须是品种到数值的映射")
        for key, raw in mapping.items():
            key = str(key).strip()
            if not key:
                raise ValueError("行情的品种/汇率代码不能为空")
            try:
                value = Decimal(str(raw))
            except Exception as exc:
                raise ValueError(f"行情 {kind}/{key} 的数值不合法") from exc
            if not value.is_finite():
                raise ValueError(f"行情 {kind}/{key} 的数值不合法")
            clean.append((kind, key, str(value)))
    if not clean:
        raise ValueError("行情快照没有任何报价")
    now = datetime.now().isoformat(timespec="seconds")
    try:
        conn.execute("DELETE FROM market_data")
        for kind, key, value in clean:
            conn.execute(
                """INSERT INTO market_data (kind, key, value, as_of, source, fetched_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (kind, key, value, d.isoformat(), source, now),
            )
        from . import audit as audit_log
        audit_log.append(conn, user["name"], "导入行情快照", "market", "MARKET",
                         f"{source}，{d.isoformat()}，{len(clean)} 条")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"market": market_meta(conn), "count": len(clean)}


def market(conn: sqlite3.Connection) -> MarketData:
    rows = conn.execute("SELECT kind, key, value, as_of FROM market_data").fetchall()
    if not rows:
        raise ValueError("没有市场数据")
    dates = {str(r["as_of"]) for r in rows}
    if len(dates) > 1:
        raise ValueError("行情快照日期不一致，请重新导入同一估值日的匹配快照")
    data = {"as_of": max(r["as_of"] for r in rows), "fx_spot": {}, "fx_forward": {}, "commodity": {}, "rates": {}}
    for row in rows:
        data[row["kind"]][row["key"]] = str(row["value"])
    return MarketData.from_dict(data)


def market_meta(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        "SELECT as_of, source, fetched_at FROM market_data ORDER BY as_of DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return {}
    count = conn.execute("SELECT COUNT(*) FROM market_data").fetchone()[0]
    return {"as_of": row["as_of"], "source": row["source"] or "", "fetched_at": row["fetched_at"] or "",
            "count": int(count)}


def refresh_market(conn: sqlite3.Connection, user: dict) -> dict:
    from . import mode

    if mode.is_standalone():
        raise ValueError("独立运行模式使用本地行情快照，不联网刷新；请到系统设置切换为“联网运行”")
    data = market_feed.update(conn, actor=user["name"])
    return {"market": market_meta(conn), "quotes": data}


def scenario_definitions() -> list[dict]:
    return [dict(item) for item in SCENARIO_DEFS]


def scenario_analysis(conn: sqlite3.Connection, payload: dict | None = None, user: dict | None = None) -> dict:
    payload = payload or {}
    if payload.get("code"):
        spec = scenario_def(payload["code"])
    else:
        try:
            fx = float(payload.get("fx", 0.0))
            commodity = float(payload.get("commodity", 0.0))
            rate_bps = float(payload.get("rateBps", 0.0))
        except (TypeError, ValueError) as exc:
            raise ValueError("自定义情景的冲击幅度必须是数字") from exc
        if fx <= -1 or commodity <= -1:
            raise ValueError("外币或商品冲击不能小于 -100%")
        if abs(fx) > 10 or abs(commodity) > 10 or abs(rate_bps) > 100000:
            raise ValueError("自定义情景的冲击幅度过大")
        spec = {
            "code": "custom", "label": "自定义情景",
            "description": f"外币 {fx:+.2%}、商品 {commodity:+.2%}、利率 {rate_bps:+.0f}bp",
            "fx": fx, "commodity": commodity, "rateBps": rate_bps,
        }
    base_market = market(conn)
    shocked = shock_market(base_market, spec.get("fx", 0), spec.get("commodity", 0), spec.get("rateBps", 0))
    rows = []
    for row in _active_rows(conn, _scope_for(conn, user)):
        rel = _load_relation(row)
        try:
            val = _load_valuation(conn, row["id"])
            base_m = measure(rel, val)
            base_eff = assess_effectiveness(rel, val)
            instrument, hedged = price_revalue(rel, shocked)
            sim_val = Valuation(as_of=shocked.as_of, instrument_fv=instrument, hedged_pv=hedged,
                                spot_component=None)
            sim_m = measure(rel, sim_val)
            sim_eff = assess_effectiveness(rel, sim_val)
            rows.append({
                "relationId": row["id"], "name": row["name"],
                "baseReserve": float(base_m.total_oci),
                "scenarioReserve": float(sim_m.total_oci),
                "reserveDelta": float(sim_m.total_oci - base_m.total_oci),
                "baseIneffective": float(base_m.ineffective_pnl),
                "scenarioIneffective": float(sim_m.ineffective_pnl),
                "ineffectiveDelta": float(sim_m.ineffective_pnl - base_m.ineffective_pnl),
                "baseConclusion": base_eff.conclusion.label,
                "scenarioConclusion": sim_eff.conclusion.label,
                "baseInstrument": float(val.instrument_fv),
                "scenarioInstrument": float(instrument),
                "baseHedged": float(val.hedged_pv),
                "scenarioHedged": float(hedged),
            })
        except Exception as exc:
            rows.append({
                "relationId": row["id"], "name": row["name"],
                "error": str(exc),
            })
    ok = [r for r in rows if "error" not in r]
    return {
        "asOf": base_market.as_of.isoformat(),
        "period": (db.app_meta(conn, "meta") or {}).get("asOf", "")[:7],
        "scenario": spec,
        "base": {"reserve": round(sum(r["baseReserve"] for r in ok), 2),
                 "ineffective": round(sum(r["baseIneffective"] for r in ok), 2)},
        "summary": {"reserve": round(sum(r["scenarioReserve"] for r in ok), 2),
                    "ineffective": round(sum(r["scenarioIneffective"] for r in ok), 2),
                    "reserveDelta": round(sum(r["reserveDelta"] for r in ok), 2),
                    "ineffectiveDelta": round(sum(r["ineffectiveDelta"] for r in ok), 2)},
        "rows": rows,
        "skipped": len(rows) - len(ok),
        "note": "情景结果为曲线重算的管理测算，不写入账面；上游手工估值的关系可能因缺少曲线条款被跳过。",
    }


SCENARIO_RESERVE_PCT = 0.10
SCENARIO_EXPOSURE_PCT = 0.10
SCENARIO_TRANSLATION_ABS = 100000.0


def scenario_settings(conn: sqlite3.Connection) -> dict:
    meta = db.app_meta(conn, "scenarioPolicy") or {}
    def num(key, default):
        try:
            return float(meta.get(key, default))
        except Exception:
            return float(default)
    return {
        "reservePct": num("reservePct", SCENARIO_RESERVE_PCT),
        "exposurePct": num("exposurePct", SCENARIO_EXPOSURE_PCT),
        "translationAbs": num("translationAbs", SCENARIO_TRANSLATION_ABS),
    }


def set_scenario_settings(conn: sqlite3.Connection, payload: dict, user: dict) -> dict:
    from . import audit

    if user.get("role") != "admin":
        raise PermissionError("只有管理员可以修改情景阈值")
    current = scenario_settings(conn)
    values = {}
    for key in ("reservePct", "exposurePct", "translationAbs"):
        raw = payload.get(key, current[key])
        try:
            value = float(raw)
        except Exception as exc:
            raise ValueError(f"{key} 不是数字") from exc
        if value < 0:
            raise ValueError(f"{key} 不能为负数")
        values[key] = value
    conn.execute(
        """INSERT INTO app_meta (key, value) VALUES ('scenarioPolicy', ?)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
        (json.dumps(values, ensure_ascii=False),),
    )
    audit.append(conn, user["name"], "修改情景阈值", "settings", "scenarioPolicy",
                 f"储备 {values['reservePct']:.2%}，敞口 {values['exposurePct']:.2%}，折算 {values['translationAbs']:,.0f}")
    conn.commit()
    return scenario_settings(conn)


def scenario_alert_states(conn: sqlite3.Connection, period: str | None = None) -> dict[str, dict]:
    if period is None:
        period = ((db.app_meta(conn, "meta") or {}).get("asOf") or "")[:7]
    return {r["alert_id"]: {"status": r["status"], "note": r["note"] or "",
                            "actedBy": r["acted_by"], "actedAt": r["acted_at"]}
            for r in conn.execute("SELECT * FROM scenario_alert_state WHERE period = ?", (period,)).fetchall()}


def set_scenario_alert_state(conn: sqlite3.Connection, alert_id: str, action: str, note: str,
                             user: dict) -> dict:
    from . import audit

    if action not in ("ack", "ignore"):
        raise ValueError("action 只能是 ack 或 ignore")
    if alert_id not in ("SCENARIO-RESERVE", "SCENARIO-EXPOSURE", "SCENARIO-TRANSLATION"):
        raise ValueError("未知情景预警")
    period = ((db.app_meta(conn, "meta") or {}).get("asOf") or "")[:7]
    status = "ack" if action == "ack" else "ignored"
    conn.execute(
        """INSERT INTO scenario_alert_state (id, period, alert_id, status, note, acted_by, acted_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(period, alert_id) DO UPDATE SET
             status = excluded.status, note = excluded.note,
             acted_by = excluded.acted_by, acted_at = excluded.acted_at""",
        (f"SAS-{period}-{alert_id}", period, alert_id, status, note, user["name"],
         datetime.now().isoformat(timespec="seconds")),
    )
    audit.append(conn, user["name"], "处理情景预警", "scenario_alert", alert_id,
                 f"{status}；{note or '无说明'}")
    conn.commit()
    return {"period": period, "alertId": alert_id, "status": status, "note": note}


def scenario_alerts(analysis: dict, settings: dict | None = None) -> list[dict]:
    """情景结果超过阈值时生成异常队列项目。"""
    settings = settings or {"reservePct": SCENARIO_RESERVE_PCT,
                            "exposurePct": SCENARIO_EXPOSURE_PCT,
                            "translationAbs": SCENARIO_TRANSLATION_ABS}
    base = analysis.get("base", {})
    delta = analysis.get("delta", {})
    alerts = []

    def pct_alert(code, title, metric, value, base_value, pct):
        if pct <= 0:
            return
        if base_value and abs(value) > abs(base_value) * pct:
            alerts.append({
                "id": f"SCENARIO-{code}", "code": f"SCENARIO_{code}", "severity": "warn",
                "title": title, "metric": metric, "value": round(value, 2),
                "threshold": round(abs(base_value) * pct, 2),
                "detail": f"基准 {base_value:,.2f}，情景变动 {value:,.2f}，超过 {pct:.0%} 阈值",
            })

    pct_alert("RESERVE", "情景下合并净储备变动超阈值", "netReserve",
              float(delta.get("netReserve", 0)), float(base.get("netReserve", 0)), settings["reservePct"])
    pct_alert("EXPOSURE", "情景下集团净敞口变动超阈值", "exposure",
              float(delta.get("exposure", 0)), float(base.get("exposure", 0)), settings["exposurePct"])
    translation = float(delta.get("translation", 0))
    if settings["translationAbs"] > 0 and abs(translation) > settings["translationAbs"]:
        alerts.append({
            "id": "SCENARIO-TRANSLATION", "code": "SCENARIO_TRANSLATION", "severity": "warn",
            "title": "情景下外币折算差额变动超阈值", "metric": "translation",
            "value": round(translation, 2), "threshold": settings["translationAbs"],
            "detail": f"折算差额变动 {translation:,.2f}，超过绝对阈值 {settings['translationAbs']:,.0f}",
        })
    return alerts


def group_scenario_analysis(conn: sqlite3.Connection, payload: dict | None = None,
                            user: dict | None = None) -> dict:
    """集团层情景：关系重算 + 合并抵销 + 集团净敞口 + 外币折算。"""
    base = scenario_analysis(conn, payload, user)
    cons = consolidation(conn, user)
    spec = base["scenario"]
    fx = float(spec.get("fx", 0.0) or 0.0)
    entity_delta: dict[str, dict] = {}
    for row in base["rows"]:
        if "error" in row:
            continue
        found = conn.execute("SELECT entity_id FROM hedge_relation WHERE id = ?", (row["relationId"],)).fetchone()
        if found is None:
            continue
        item = entity_delta.setdefault(found["entity_id"], {
            "reserveDelta": 0.0, "ineffectiveDelta": 0.0,
        })
        item["reserveDelta"] += float(row["reserveDelta"])
        item["ineffectiveDelta"] += float(row["ineffectiveDelta"])

    entities = []
    for entity in cons.get("entities", []):
        delta = entity_delta.get(entity["id"], {"reserveDelta": 0.0, "ineffectiveDelta": 0.0})
        entities.append({
            **entity,
            "baseReserve": entity["reserve"],
            "scenarioReserve": round(entity["reserve"] + delta["reserveDelta"], 2),
            "reserveDelta": round(delta["reserveDelta"], 2),
            "baseIneffective": entity["ineffective"],
            "scenarioIneffective": round(entity["ineffective"] + delta["ineffectiveDelta"], 2),
            "ineffectiveDelta": round(delta["ineffectiveDelta"], 2),
        })

    gross_delta = round(sum(e["reserveDelta"] for e in entities), 2)
    ineffective_delta = round(sum(e["ineffectiveDelta"] for e in entities), 2)
    base_gross = cons.get("grossSummary", {}).get("reserve", 0.0)
    base_net = cons.get("netSummary", {}).get("reserve", 0.0)
    eliminated = cons.get("eliminationSummary", {}).get("reserve", 0.0)
    scenario_gross = round(base_gross + gross_delta, 2)
    scenario_net = round(scenario_gross - eliminated, 2)
    base_exposure = consolidated_net_exposures(conn, user)["summary"]["net"]
    scenario_exposure = round(base_exposure * (1 + fx), 2)
    translation = translation_differences(conn, user)
    base_translation = translation["summary"]["translationDifference"]
    scenario_translation = round(sum(
        float(r["notional"]) * ((1 + fx) * float(r["currentRate"]) - float(r["inceptionRate"]))
        for r in translation["rows"]
    ), 2)
    alerts = scenario_alerts({"base": {"grossReserve": base_gross, "netReserve": base_net,
                                       "ineffective": cons.get("grossSummary", {}).get("ineffective", 0.0),
                                       "exposure": base_exposure, "translation": base_translation},
                               "delta": {"grossReserve": gross_delta, "netReserve": round(scenario_net - base_net, 2),
                                         "ineffective": ineffective_delta,
                                         "exposure": round(scenario_exposure - base_exposure, 2),
                                         "translation": round(scenario_translation - base_translation, 2)}},
                               scenario_settings(conn))
    states = scenario_alert_states(conn, base["period"])
    alerts_with_state = [{**a, **states.get(a["id"], {"status": "open", "note": "", "actedBy": None, "actedAt": None})}
                         for a in alerts]

    return {
        "scenario": spec, "period": base["period"],
        "base": {"grossReserve": base_gross, "netReserve": base_net,
                 "ineffective": cons.get("grossSummary", {}).get("ineffective", 0.0),
                 "exposure": base_exposure, "translation": base_translation},
        "scenarioTotals": {"grossReserve": scenario_gross, "netReserve": scenario_net,
                           "ineffective": round(cons.get("grossSummary", {}).get("ineffective", 0.0) + ineffective_delta, 2),
                           "exposure": scenario_exposure, "translation": scenario_translation},
        "delta": {"grossReserve": gross_delta, "netReserve": round(scenario_net - base_net, 2),
                  "ineffective": ineffective_delta, "exposure": round(scenario_exposure - base_exposure, 2),
                  "translation": round(scenario_translation - base_translation, 2)},
        "entities": entities, "rows": base["rows"], "skipped": base["skipped"],
        "eliminationSummary": cons.get("eliminationSummary"),
        "thresholds": scenario_settings(conn),
        "alerts": alerts_with_state,
        "note": "合并情景只做管理测算，不写入账面；抵销金额按当前台账保持不变。",
    }


def revalue(conn: sqlite3.Connection, relation_id: str, user: dict) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] in ("pending", "terminated"):
        raise ValueError("待复核或已终止的关系不能重估")

    rel = _load_relation(row)
    window = reporting_window(conn)
    old_val = _load_valuation(conn, relation_id)
    try:
        mkt = market(conn)
    except ValueError as exc:
        raise ValueError("缺少本任务行情快照，无法重估；请先导入匹配行情，原估值未改动") from exc
    if not (window["start"] <= mkt.as_of.isoformat() <= window["end"]):
        raise ValueError(
            f"行情日期 {mkt.as_of.isoformat()} 不在当前报告区间 {window['start']} 至 {window['end']}；"
            "请导入匹配估值日的行情，原估值未改动"
        )
    # 重估既会改原估值，也会把主估值日改为行情日；任一端落在已关账月份都拒绝。
    for locked_period in {_period_of(old_val), mkt.as_of.strftime("%Y-%m")}:
        if _period_closed(conn, locked_period):
            raise ValueError(f"{locked_period} 期间已关账，不能重估或移动主估值，原估值未改动")
    try:
        instrument_fv, hedged_pv = price_revalue(rel, mkt)
    except ValueError as exc:
        raise ValueError(f"缺少与当前关系匹配的行情快照：{exc}；请先导入匹配行情，原估值未改动") from exc

    conn.execute(
        """UPDATE valuation SET as_of = ?, instrument_fv = ?, hedged_pv = ?
           WHERE relation_id = ? AND is_primary = 1""",
        (mkt.as_of.isoformat(), str(instrument_fv), str(hedged_pv), relation_id),
    )
    add_audit(conn, user["name"], "按市场数据重估", relation_id,
              f"工具 {instrument_fv:,.2f}，被套期项目 {hedged_pv:,.2f}")
    conn.commit()
    return get_relation(conn, relation_id)


def create_net_investment(conn: sqlite3.Connection, payload: dict, user: dict) -> dict:
    entity_id = payload.get("entityId") or "E-001"
    entity = conn.execute("SELECT * FROM entity WHERE id = ?", (entity_id,)).fetchone()
    if entity is None:
        raise ValueError("主体不存在")

    notional = money(payload.get("notional") or 0)
    if notional <= 0:
        raise ValueError("净投资金额必须大于零")
    instrument_notional = money(payload.get("instrumentNotional") or notional)
    currency = (payload.get("currency") or "USD").upper()
    if len(currency) != 3 or not currency.isalpha():
        raise ValueError("币种不合法")

    as_of = (db.app_meta(conn, "meta") or {}).get("asOf", date.today().isoformat())
    if _period_closed(conn, str(as_of)[:7]):
        raise ValueError("本期已关账，不能新增本期套期关系")
    end = f"{int(as_of[:4]) + 1}{as_of[4:]}"
    existing = conn.execute("SELECT COUNT(*) FROM hedge_relation WHERE id LIKE 'H-NI-%'").fetchone()[0]
    relation_id = f"H-NI-{existing + 1:03d}"
    instrument_ref = f"NI-FX-{existing + 1:03d}"
    ratio_value = ratio(instrument_notional / notional)

    relation = {
        "id": relation_id,
        "name": payload.get("name") or "境外经营净投资套期",
        "entity": entity["name"],
        "type": "net_investment",
        "hedged": {
            "ref": f"NI-{existing + 1:03d}",
            "description": payload.get("description") or "境外子公司净资产份额",
            "kind": "net_investment",
            "notional": float(notional),
            "currency": currency,
            "maturity": end,
            "risk": "fx",
        },
        "instrument": {
            "ref": instrument_ref,
            "description": "远期结汇合约",
            "kind": "forward",
            "notional": float(instrument_notional),
            "currency": currency,
            "start": as_of,
            "end": end,
            "counterparty": payload.get("counterparty") or "中国银行",
            "credit_rating": "AA+",
            "terms": {
                "direction": "sell",
                "contract_rate": str(payload.get("contractRate") or "7.0000"),
                "inception_spot": str(payload.get("inceptionSpot") or "7.0000"),
                "hedged_direction": "inflow",
            },
        },
        "ratio": float(ratio_value),
        "designated_on": as_of,
        "method": "定性经济关系分析 + 美元抵销法",
        "correlation": 0.98,
    }
    ratio_policy.snapshot_relation(conn, relation)

    conn.execute(
        """INSERT INTO instrument
           (id, ref, kind, notional, currency, start_date, end_date, counterparty,
            credit_rating, is_derivative, is_written_option, description)
           VALUES (?, ?, 'forward', ?, ?, ?, ?, ?, 'AA+', 1, 0, '远期结汇合约')""",
        (instrument_ref, instrument_ref, str(instrument_notional), currency, as_of, end,
         payload.get("counterparty") or "中国银行"),
    )
    conn.execute(
        """INSERT INTO hedge_relation
           (id, name, entity_id, type, status, instrument_id, ratio, designated_on, method,
            risk, pair, objective, strategy, ineffective_reason, ratio_basis,
            payload_json, display_json, doc_complete, doc_status, version)
           VALUES (?, ?, ?, 'net_investment', 'active', ?, ?, ?, ?, 'fx', ?, ?, ?, ?, ?, ?, ?, 0, 'pending', 1)""",
        (relation_id, relation["name"], entity_id, instrument_ref, str(ratio_value), as_of,
         relation["method"], f"{currency}/CNY",
         "对冲境外经营净投资的汇率风险。", "按净投资金额的一定比例卖出外币远期。",
         "汇率与远期点差变动。", f"工具 {instrument_notional:,.2f} / 净投资 {notional:,.2f}",
         json.dumps(relation, ensure_ascii=False),
         json.dumps({"amountLabel": f"{currency} {notional:,.0f}",
                     "notionalLabel": f"{currency} {instrument_notional:,.0f}",
                     "rate": str(payload.get("contractRate") or "7.0000"),
                     "instrumentKindLabel": "远期", "creditRating": "AA+"}, ensure_ascii=False)),
    )
    conn.execute(
        """INSERT INTO valuation
           (id, relation_id, as_of, instrument_fv, hedged_pv, source, is_primary)
           VALUES (?, ?, ?, 0, 0, '系统快照', 1)""",
        (f"V-{relation_id}", relation_id, as_of),
    )
    add_audit(conn, user["name"], "指定净投资套期", relation_id, f"净投资 {notional:,.2f} {currency}")
    conn.commit()
    return get_relation(conn, relation_id)


def dispose_net_investment(conn: sqlite3.Connection, relation_id: str, portion,
                           user: dict, reason: str = "") -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["type"] != "net_investment":
        raise ValueError("只有境外经营净投资套期支持处置")
    if row["status"] not in ("active", "warning"):
        raise ValueError("关系已终止或不可处置")

    ratio_value = Decimal(str(portion))
    if ratio_value <= 0 or ratio_value > 1:
        raise ValueError("处置比例必须在 0 到 1 之间")

    rel = _load_relation(row)
    val = _load_valuation(conn, relation_id)
    period = _period_of(val)
    if _period_closed(conn, period):
        raise ValueError("本期已关账，不能处置")

    ledger = conn.execute(
        "SELECT * FROM reserve_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
    ).fetchone()
    reserve = _yuan(ledger["closing_cents"]) if ledger else measure(rel, val).deferred_oci
    amount = money(reserve * ratio_value)

    if amount != 0:
        entry = journal_reclassify(
            amount, "pl", val.as_of, accounts=load_accounts(),
            oci_role="oci_ni", summary="处置境外经营，储备转损益",
        )
        count = conn.execute(
            "SELECT COUNT(*) FROM journal_entry WHERE relation_id = ? AND entry_type = 'disposal'",
            (relation_id,),
        ).fetchone()[0]
        eid = f"JE-{relation_id}-{period.replace('-', '')}-D{count + 1}"
        conn.execute(
            """INSERT INTO journal_entry
               (id, relation_id, period, entry_date, no, entry_type, summary, status, version, source_json)
               VALUES (?, ?, ?, ?, ?, 'disposal', ?, 'draft', 1, NULL)""",
            (eid, relation_id, period, val.as_of.isoformat(), f"记-{count + 11:02d}",
             "处置境外经营，储备转损益"),
        )
        for line_no, line in enumerate(entry.lines, start=1):
            conn.execute(
                """INSERT INTO journal_line
                   (id, entry_id, line_no, account_code, account_name, debit, credit)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (f"{eid}-{line_no}", eid, line_no, line.code, line.account,
                 str(line.debit), str(line.credit)),
            )
        additions = _yuan(ledger["additions_cents"]) if ledger else reserve
        reclassified = (_yuan(ledger["reclassified_cents"]) if ledger else Decimal("0")) + amount
        sync_reserve_ledger(conn, relation_id, period, additions, reclassified)

    payload = json.loads(row["payload_json"])
    remaining = Decimal("1") - ratio_value
    display = json.loads(row["display_json"] or "{}")
    if remaining > 0:
        hedged_notional = money(Decimal(str(payload["hedged"]["notional"])) * remaining)
        instrument_notional = money(Decimal(str(payload["instrument"]["notional"])) * remaining)
        payload["hedged"]["notional"] = str(hedged_notional)
        payload["instrument"]["notional"] = str(instrument_notional)
        display["amountLabel"] = _scale_label(
            display.get("amountLabel", ""), hedged_notional, payload["hedged"].get("currency", "CNY"))
        display["notionalLabel"] = _scale_label(
            display.get("notionalLabel", ""), instrument_notional, payload["instrument"].get("currency", "CNY"))

    version = int(row["version"] or 1) + 1
    status = "terminated" if remaining == 0 else row["status"]
    conn.execute(
        """UPDATE hedge_relation
           SET status = ?, version = ?, payload_json = ?, display_json = ?,
               doc_status = 'pending', doc_complete = 0, updated_at = datetime('now')
           WHERE id = ?""",
        (status, version, json.dumps(payload, ensure_ascii=False),
         json.dumps(display, ensure_ascii=False), relation_id),
    )
    conn.execute(
        """INSERT INTO approval (id, object_type, object_id, step, approver, decision, comment)
           VALUES (?, 'hedge_relation', ?, 3, ?, 'approved', ?)""",
        (f"AP-{relation_id}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}", relation_id,
         user["username"], reason or "处置境外经营"),
    )
    add_audit(conn, user["name"], "处置境外经营", relation_id,
              f"比例 {ratio_value}，转出储备 {amount:,.2f}，版本 v{version}")
    conn.commit()
    return get_relation(conn, relation_id)


def update_relation(conn: sqlite3.Connection, relation_id: str, payload: dict, user: dict) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] in ("terminated", "archived"):
        raise ValueError("已终止的关系不能修改，请重新指定新关系")

    val = _load_valuation(conn, relation_id)
    period = _period_of(val)
    if _period_closed(conn, period):
        raise ValueError("本期已关账，不能修改关系")

    entries = conn.execute(
        "SELECT status FROM journal_entry WHERE relation_id = ? AND period = ? AND entry_type = 'period'",
        (relation_id, period),
    ).fetchall()
    if any(e["status"] in ("reviewed", "posted") for e in entries):
        raise ValueError("本期凭证已复核，不能修改关系；请终止后重新指定")

    relation = json.loads(row["payload_json"])
    old_ratio = Decimal(str(row["ratio"]))
    hedged_notional = money(
        payload["hedgedNotional"] if payload.get("hedgedNotional") is not None else relation["hedged"]["notional"])
    instrument_notional = money(
        payload["instrumentNotional"] if payload.get("instrumentNotional") is not None
        else relation["instrument"]["notional"])
    if hedged_notional <= 0 or instrument_notional <= 0:
        raise ValueError("被套期项目和工具的名义金额必须大于零")

    end_date = payload.get("endDate") or relation["instrument"]["end"]
    try:
        end = _date_of(end_date)
        start = _date_of(relation["instrument"]["start"])
    except Exception as exc:
        raise ValueError("到期日格式错误") from exc
    if end <= start:
        raise ValueError("到期日必须晚于起始日")

    counterparty = payload.get("counterparty") or relation["instrument"]["counterparty"]
    new_ratio = ratio(instrument_notional / hedged_notional)

    relation["hedged"]["notional"] = str(hedged_notional)
    relation["instrument"]["notional"] = str(instrument_notional)
    relation["instrument"]["end"] = end.isoformat()
    relation["instrument"]["counterparty"] = counterparty
    relation["ratio"] = float(new_ratio)

    terms = relation["instrument"].setdefault("terms", {})
    if payload.get("amortRate") not in (None, ""):
        terms["amort_rate"] = str(payload["amortRate"])
    if payload.get("amortMonths") not in (None, ""):
        terms["amort_months"] = str(payload["amortMonths"])

    display = json.loads(row["display_json"] or "{}")
    display["amountLabel"] = _scale_label(
        display.get("amountLabel", ""), hedged_notional, relation["hedged"].get("currency", "CNY"))
    display["notionalLabel"] = _scale_label(
        display.get("notionalLabel", ""), instrument_notional, relation["instrument"].get("currency", "CNY"))
    display["creditRating"] = display.get("creditRating", "AA+")

    version = int(row["version"] or 1) + 1
    conn.execute(
        """UPDATE hedge_relation
           SET ratio = ?, version = ?, payload_json = ?, display_json = ?,
               doc_status = 'pending', doc_complete = 0, updated_at = datetime('now')
           WHERE id = ?""",
        (str(new_ratio), version, json.dumps(relation, ensure_ascii=False),
         json.dumps(display, ensure_ascii=False), relation_id),
    )
    conn.execute(
        """UPDATE instrument SET notional = ?, end_date = ?, counterparty = ? WHERE id = ?""",
        (str(instrument_notional), end.isoformat(), counterparty, relation["instrument"]["ref"]),
    )
    conn.execute(
        """INSERT INTO approval (id, object_type, object_id, step, approver, decision, comment)
           VALUES (?, 'hedge_relation', ?, 1, ?, 'approved', ?)""",
        (f"AP-{relation_id}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}", relation_id,
         user["username"], payload.get("reason") or "修改关系"),
    )
    add_audit(conn, user["name"], "修改关系", relation_id,
              f"比率 {old_ratio} → {new_ratio}，工具 {instrument_notional:,.2f}，版本 v{version}")
    conn.commit()
    return get_relation(conn, relation_id)


def rebalance(conn: sqlite3.Connection, relation_id: str, side: str, new_notional,
              user: dict, reason: str = "") -> dict:
    if side not in ("instrument", "hedged"):
        raise ValueError("side 只能是 instrument 或 hedged")
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] not in ("active", "warning"):
        raise ValueError("只有生效中的关系可以再平衡")

    val = _load_valuation(conn, relation_id)
    period = _period_of(val)
    if _period_closed(conn, period):
        raise ValueError("本期已关账，不能再平衡")

    notional = money(new_notional)
    if notional <= 0:
        raise ValueError("新的名义金额必须大于零")

    payload = json.loads(row["payload_json"])
    display = json.loads(row["display_json"] or "{}")
    if side == "instrument":
        payload["instrument"]["notional"] = str(notional)
        display["notionalLabel"] = f"{notional:,.0f} {payload['instrument']['currency']}"
    else:
        payload["hedged"]["notional"] = str(notional)

    new_ratio = ratio(Decimal(str(payload["instrument"]["notional"])) / Decimal(str(payload["hedged"]["notional"])))
    payload["ratio"] = str(new_ratio)

    rel = _load_relation(row)
    m = measure(rel, val)
    version = int(row["version"] or 1) + 1

    conn.execute(
        """UPDATE hedge_relation
           SET payload_json = ?, display_json = ?, ratio = ?, version = ?,
               doc_status = 'pending', doc_complete = 0, updated_at = datetime('now')
           WHERE id = ?""",
        (json.dumps(payload, ensure_ascii=False), json.dumps(display, ensure_ascii=False),
         str(new_ratio), version, relation_id),
    )
    conn.execute(
        """INSERT INTO approval (id, object_type, object_id, step, approver, decision, comment)
           VALUES (?, 'hedge_relation', ?, 2, ?, 'approved', ?)""",
        (f"AP-{relation_id}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}", relation_id,
         user["username"], reason or "再平衡"),
    )
    add_audit(conn, user["name"], "套期再平衡", relation_id,
              f"{side} 调整为 {notional:,.2f}，比率 {new_ratio}，调整前无效部分 {m.ineffective_pnl:,.2f}，版本 v{version}")
    conn.commit()
    return get_relation(conn, relation_id)


def terminate(conn: sqlite3.Connection, relation_id: str, treatment: str,
              user: dict, reason: str = "", portion=1, forecast_probable=None) -> dict:
    if treatment not in ("retain", "release"):
        raise ValueError("treatment 只能是 retain 或 release")
    if forecast_probable is True and treatment == "release":
        raise ValueError("预期交易仍很可能发生，储备应保留，不能转损益")
    if forecast_probable is False and treatment == "retain":
        raise ValueError("预期交易不再发生，储备应转损益，不能保留")
    try:
        portion_value = Decimal(str(portion))
    except Exception as exc:
        raise ValueError("终止比例必须是数字") from exc
    if portion_value <= 0 or portion_value > 1:
        raise ValueError("终止比例必须在 0 到 1 之间")

    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] not in ("active", "warning"):
        raise ValueError("只有生效中的关系可以终止")

    rel = _load_relation(row)
    val = _load_valuation(conn, relation_id)
    period = _period_of(val)
    if _period_closed(conn, period):
        raise ValueError("本期已关账，不能终止")

    ledger = conn.execute(
        "SELECT * FROM reserve_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
    ).fetchone()
    reserve = _yuan(ledger["closing_cents"]) if ledger else measure(rel, val).deferred_oci
    amount = money(reserve * portion_value)
    partial = portion_value < Decimal("1")

    if treatment == "release" and amount != 0:
        entry = journal_reclassify(amount, "pl", val.as_of, accounts=load_accounts())
        count = conn.execute(
            "SELECT COUNT(*) FROM journal_entry WHERE relation_id = ? AND period = ? AND entry_type = 'terminate'",
            (relation_id, period),
        ).fetchone()[0]
        eid = f"JE-{relation_id}-{period.replace('-', '')}-T{count + 1}"
        conn.execute(
            """INSERT INTO journal_entry
               (id, relation_id, period, entry_date, no, entry_type, summary, status, version, source_json)
               VALUES (?, ?, ?, ?, ?, 'terminate', ?, 'draft', 1, NULL)""",
            (eid, relation_id, period, val.as_of.isoformat(), f"记-{count + 9:02d}",
             "部分终止套期，储备按比例转损益" if partial else "终止套期，储备转损益"),
        )
        for line_no, line in enumerate(entry.lines, start=1):
            conn.execute(
                """INSERT INTO journal_line
                   (id, entry_id, line_no, account_code, account_name, debit, credit)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (f"{eid}-{line_no}", eid, line_no, line.code, line.account,
                 str(line.debit), str(line.credit)),
            )
        additions = _yuan(ledger["additions_cents"]) if ledger else reserve
        reclassified = (_yuan(ledger["reclassified_cents"]) if ledger else Decimal("0")) + amount
        sync_reserve_ledger(conn, relation_id, period, additions, reclassified)

    version = int(row["version"] or 1) + 1
    remaining = Decimal("1") - portion_value
    if remaining > 0:
        payload = json.loads(row["payload_json"])
        hedged_notional = money(Decimal(str(payload["hedged"]["notional"])) * remaining)
        instrument_notional = money(Decimal(str(payload["instrument"]["notional"])) * remaining)
        payload["hedged"]["notional"] = str(hedged_notional)
        payload["instrument"]["notional"] = str(instrument_notional)
        display = json.loads(row["display_json"] or "{}")
        display["amountLabel"] = _scale_label(
            display.get("amountLabel", ""), hedged_notional, payload["hedged"].get("currency", "CNY"))
        display["notionalLabel"] = _scale_label(
            display.get("notionalLabel", ""), instrument_notional, payload["instrument"].get("currency", "CNY"))
        conn.execute(
            """UPDATE hedge_relation
               SET status = ?, version = ?, payload_json = ?, display_json = ?,
                   doc_status = 'pending', doc_complete = 0, updated_at = datetime('now')
               WHERE id = ?""",
            (row["status"], version, json.dumps(payload, ensure_ascii=False),
             json.dumps(display, ensure_ascii=False), relation_id),
        )
    else:
        conn.execute(
            """UPDATE hedge_relation
               SET status = 'terminated', version = ?, doc_status = 'pending', doc_complete = 0,
                   updated_at = datetime('now')
               WHERE id = ?""",
            (version, relation_id),
        )

    conn.execute(
        """INSERT INTO approval (id, object_type, object_id, step, approver, decision, comment)
           VALUES (?, 'hedge_relation', ?, 2, ?, 'approved', ?)""",
        (f"AP-{relation_id}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}", relation_id,
         user["username"], reason or ("部分终止" if partial else "终止套期")),
    )
    add_audit(conn, user["name"], "部分终止套期" if partial else "终止套期", relation_id,
              f"比例 {portion_value}，储备处理 {treatment}，释放 {amount:,.2f}，版本 v{version}")
    conn.commit()
    return get_relation(conn, relation_id)




ROLES = ("accountant", "reviewer", "auditor", "admin")


def _audit_admin(conn, actor: dict, action: str, object_type: str, object_id: str, detail: str) -> None:
    from . import audit

    audit.append(conn, actor["name"], action, object_type, object_id, detail)


def list_users(conn: sqlite3.Connection) -> list[dict]:
    from . import auth

    return [
        {
            "id": row["id"], "username": row["username"], "name": row["name"],
            "role": row["role"], "active": bool(row["active"]),
            "entityIds": auth.entity_ids(conn, row["id"]),
        }
        for row in conn.execute("SELECT * FROM app_user ORDER BY id").fetchall()
    ]


def create_user_admin(conn: sqlite3.Connection, payload: dict, actor: dict) -> dict:
    from . import auth

    username = (payload.get("username") or "").strip()
    name = (payload.get("name") or "").strip()
    role = payload.get("role") or "accountant"
    password = payload.get("password") or ""
    if not username or not name:
        raise ValueError("用户名和姓名不能为空")
    if role not in ROLES:
        raise ValueError("角色不合法")
    if len(password) < 8:
        raise ValueError("密码至少 8 位")
    if conn.execute("SELECT 1 FROM app_user WHERE username = ?", (username,)).fetchone():
        raise ValueError("用户名已存在")

    entity_ids = payload.get("entityIds") or []
    known = {r["id"] for r in conn.execute("SELECT id FROM entity").fetchall()}
    if set(entity_ids) - known:
        raise ValueError("主体不存在")

    rows = conn.execute("SELECT id FROM app_user WHERE id LIKE 'U-%'").fetchall()
    seq = max([int(r["id"].split("-")[-1]) for r in rows] + [0]) + 1
    user_id = f"U-{seq:03d}"
    auth.create_user(conn, user_id, username, name, role, password, entity_ids)
    _audit_admin(conn, actor, "新增用户", "user", user_id, f"{username} / {role}")
    conn.commit()
    return {"id": user_id, "username": username, "name": name, "role": role,
            "active": True, "entityIds": entity_ids}


def reset_user_password(conn: sqlite3.Connection, user_id: str, password: str, actor: dict) -> None:
    from . import auth

    if conn.execute("SELECT 1 FROM app_user WHERE id = ?", (user_id,)).fetchone() is None:
        raise KeyError(user_id)
    auth.set_password(conn, user_id, password)
    _audit_admin(conn, actor, "重置密码", "user", user_id, "密码已重置，旧会话失效")
    conn.commit()


def set_user_active(conn: sqlite3.Connection, user_id: str, active: bool, actor: dict) -> None:
    from . import auth

    row = conn.execute("SELECT * FROM app_user WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise KeyError(user_id)
    if not active:
        if row["id"] == actor["id"]:
            raise ValueError("不能停用当前登录账号")
        if row["role"] == "admin":
            admins = conn.execute(
                "SELECT COUNT(*) FROM app_user WHERE role = 'admin' AND active = 1"
            ).fetchone()[0]
            if admins <= 1:
                raise ValueError("至少保留一个启用的管理员")
    auth.set_active(conn, user_id, active)
    _audit_admin(conn, actor, "启用用户" if active else "停用用户", "user", user_id, row["username"])
    conn.commit()


def set_user_entities(conn: sqlite3.Connection, user_id: str, entity_ids: list[str], actor: dict) -> None:
    from . import auth

    if conn.execute("SELECT 1 FROM app_user WHERE id = ?", (user_id,)).fetchone() is None:
        raise KeyError(user_id)
    known = {r["id"] for r in conn.execute("SELECT id FROM entity").fetchall()}
    if set(entity_ids) - known:
        raise ValueError("主体不存在")
    auth.set_entities(conn, user_id, entity_ids)
    _audit_admin(conn, actor, "设置数据范围", "user", user_id, "、".join(entity_ids) or "全部")
    conn.commit()


def list_entities(conn: sqlite3.Connection) -> list[dict]:
    return [
        {"id": row["id"], "name": row["name"], "currency": row["functional_currency"],
         "parentId": row["parent_id"]}
        for row in conn.execute("SELECT * FROM entity ORDER BY id").fetchall()
    ]


def entity_hierarchy(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT * FROM entity ORDER BY id").fetchall()
    by_id = {r["id"]: r for r in rows}
    children: dict[str, list[str]] = {}
    for row in rows:
        parent = row["parent_id"] if row["parent_id"] in by_id else None
        children.setdefault(parent or "", []).append(row["id"])
    result = []
    def walk(entity_id, level):
        row = by_id[entity_id]
        kids = children.get(entity_id, [])
        root = entity_id
        cursor = row["parent_id"]
        while cursor in by_id:
            root = cursor
            cursor = by_id[cursor]["parent_id"]
        result.append({
            "id": entity_id, "name": row["name"], "parentId": row["parent_id"],
            "parentName": (by_id[row["parent_id"]]["name"] if row["parent_id"] in by_id else ""),
            "rootId": root, "rootName": by_id[root]["name"],
            "currency": row["functional_currency"], "level": level,
            "children": kids, "childCount": len(kids),
        })
        for child in kids:
            walk(child, level + 1)
    for root in children.get("", []):
        walk(root, 0)
    return {"rows": result, "roots": children.get("", []),
            "summary": {"entities": len(rows), "roots": len(children.get("", []))}}


def set_entity_parent(conn: sqlite3.Connection, entity_id: str, parent_id: str | None,
                      user: dict) -> dict:
    from . import audit

    if user.get("role") != "admin":
        raise PermissionError("只有管理员可以设置主体层级")
    row = conn.execute("SELECT * FROM entity WHERE id = ?", (entity_id,)).fetchone()
    if row is None:
        raise KeyError(entity_id)
    parent_id = parent_id or None
    if parent_id:
        if parent_id == entity_id:
            raise ValueError("主体不能把自己设为上级")
        if conn.execute("SELECT 1 FROM entity WHERE id = ?", (parent_id,)).fetchone() is None:
            raise ValueError(f"上级主体不存在：{parent_id}")
        cursor = parent_id
        seen = set()
        while cursor and cursor not in seen:
            seen.add(cursor)
            if cursor == entity_id:
                raise ValueError("主体层级不能形成循环")
            parent = conn.execute("SELECT parent_id FROM entity WHERE id = ?", (cursor,)).fetchone()
            cursor = parent["parent_id"] if parent else None
    conn.execute("UPDATE entity SET parent_id = ? WHERE id = ?", (parent_id, entity_id))
    audit.append(conn, user["name"], "设置上级主体", "entity", entity_id,
                 f"上级主体：{parent_id or '无'}")
    conn.commit()
    return {"id": entity_id, "parentId": parent_id}


def create_entity(conn: sqlite3.Connection, payload: dict, actor: dict) -> dict:
    name = (payload.get("name") or "").strip()
    currency = (payload.get("currency") or "CNY").strip().upper()
    if not name:
        raise ValueError("主体名称不能为空")
    if len(currency) != 3 or not currency.isalpha():
        raise ValueError("功能货币必须是三位字母代码")
    rows = conn.execute("SELECT id FROM entity WHERE id LIKE 'E-%'").fetchall()
    seq = max([int(r["id"].split("-")[-1]) for r in rows] + [0]) + 1
    entity_id = payload.get("id") or f"E-{seq:03d}"
    if conn.execute("SELECT 1 FROM entity WHERE id = ?", (entity_id,)).fetchone():
        raise ValueError("主体编码已存在")
    conn.execute("INSERT INTO entity (id, name, functional_currency) VALUES (?, ?, ?)",
                 (entity_id, name, currency))
    _audit_admin(conn, actor, "新增主体", "entity", entity_id, name)
    conn.commit()
    return {"id": entity_id, "name": name, "currency": currency}


WEAK_RATINGS = {"BBB", "BB", "B", "CCC", "CC", "C", "D"}


def inception_gate(conn: sqlite3.Connection, row: sqlite3.Row) -> tuple[list[str], list[str]]:
    """指定与审批前的硬门槛和提示。"""
    rel = _load_relation(row)
    blockers: list[str] = []
    warnings: list[str] = []

    timing = _designation_timing(conn, row, rel)
    blockers.extend(timing["blockers"])
    warnings.extend(timing["warnings"])

    if rel.instrument.is_written_option:
        blockers.append("签出期权不能作为套期工具")
    if rel.hedged.kind.value == "forecast" and not rel.hedged.is_probable:
        blockers.append("预期交易未标记为极可能发生")
    if (rel.instrument.credit_rating or "").upper() in WEAK_RATINGS:
        blockers.append(f"对手方评级 {rel.instrument.credit_rating} 偏低，信用风险可能占主导")
    if rel.correlation is not None and rel.correlation < Decimal("0.8"):
        blockers.append(f"经济关系相关系数 {rel.correlation} 低于 0.80")

    if not (rel.rebalancing_floor <= rel.ratio <= rel.rebalancing_cap):
        warnings.append(f"套期比率 {rel.ratio} 不在内控区间 {rel.rebalancing_floor}–{rel.rebalancing_cap}")

    memo = conn.execute(
        "SELECT 1 FROM attachment WHERE object_id = ? AND category = 'memo' AND is_final = 1 LIMIT 1",
        (row["id"],),
    ).fetchone()
    if memo is None:
        warnings.append("尚未上传签字版指定备忘录")

    val = _load_valuation(conn, row["id"])
    if float(val.instrument_fv) == 0 and float(val.hedged_pv) == 0:
        warnings.append("本期估值为零，审批后需先导入或重估才能出凭证")

    return blockers, warnings


PREPARER_ACTIONS = ("指定套期关系", "修改关系", "套期再平衡", "终止套期", "部分终止套期", "处置境外经营", "导入上游数据包")
DUAL_APPROVAL_THRESHOLD = Decimal("5000000")


def approval_settings(conn: sqlite3.Connection) -> dict:
    meta = db.app_meta(conn, "approvalPolicy") or {}
    try:
        threshold = money(meta.get("dualThreshold", DUAL_APPROVAL_THRESHOLD))
    except Exception:
        threshold = DUAL_APPROVAL_THRESHOLD
    return {"dualThreshold": float(threshold), "currency": "CNY",
            "note": "达到该金额的关系需要两人审批；0 表示关闭双人审批"}


def set_approval_threshold(conn: sqlite3.Connection, amount, user: dict) -> dict:
    from . import audit

    if user.get("role") != "admin":
        raise PermissionError("只有管理员可以修改审批阈值")
    try:
        threshold = money(amount)
    except Exception as exc:
        raise ValueError("审批阈值不合法") from exc
    if threshold < 0:
        raise ValueError("审批阈值不能为负数")
    conn.execute(
        """INSERT INTO app_meta (key, value) VALUES ('approvalPolicy', ?)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
        (json.dumps({"dualThreshold": str(threshold)}, ensure_ascii=False),),
    )
    audit.append(conn, user["name"], "修改审批阈值", "settings", "approvalPolicy",
                 f"大额双人审批阈值 {threshold:,.2f}")
    conn.commit()
    return approval_settings(conn)


def set_reporting_period(conn: sqlite3.Connection, payload: dict, user: dict) -> dict:
    """管理员设置报告期窗口。

    periodStart / periodEnd 是实际检查区间；asOf 取区间结束日。
    period 是前端显示名称。原本按 asOf 所在月份的披露模板同步移到新的期末月份，
    避免下一次 db.init 自动补模板时重复插入。
    """
    from . import audit

    if user.get("role") != "admin":
        raise PermissionError("只有管理员可以修改报告期间")
    start = str(payload.get("periodStart") or "").strip()
    end = str(payload.get("periodEnd") or "").strip()
    if not start or not end:
        raise ValueError("开始日期和结束日期必填")
    try:
        start_day = _date_of(start)
        end_day = _date_of(end)
    except ValueError as exc:
        raise ValueError("日期格式必须是 YYYY-MM-DD") from exc
    if start_day > end_day:
        raise ValueError("开始日期不能晚于结束日期")
    meta = db.app_meta(conn, "meta") or {}
    old_month = str(meta.get("asOf") or "")[:7]
    meta["periodStart"] = start_day.isoformat()
    meta["periodEnd"] = end_day.isoformat()
    meta["asOf"] = end_day.isoformat()
    meta["period"] = str(payload.get("period") or "").strip() or f"{start_day.isoformat()} 至 {end_day.isoformat()}"
    meta["periodConfirmed"] = True
    conn.execute(
        """INSERT INTO app_meta (key, value) VALUES ('meta', ?)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
        (json.dumps(meta, ensure_ascii=False),),
    )
    new_month = end_day.isoformat()[:7]
    # 切换期间不清空、不迁移旧期间披露：按目标期间和编码补齐缺项即可。
    from .disclosure_template import seed_disclosure_template
    seed_disclosure_template(conn, new_month)
    audit.append(conn, user["name"], "修改报告期间", "settings", "reportingPeriod",
                 f"{meta['period']}（{meta['periodStart']} 至 {meta['periodEnd']}）")
    conn.commit()
    return {"meta": meta, "period": new_month, "window": reporting_window(conn)}


def ratio_control_policy(conn: sqlite3.Connection) -> dict:
    return ratio_policy.policy_view(conn)


def set_ratio_control_policy(conn: sqlite3.Connection, payload: dict, user: dict) -> dict:
    if user.get("role") != "admin":
        raise PermissionError("只有管理员可以修改套期比率内控区间")
    return ratio_policy.set_policy(conn, payload, user)


def approval_policy(conn: sqlite3.Connection, relation_id: str, user: dict | None = None) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    prep = conn.execute(
        f"""SELECT actor, action, created_at FROM audit_log
            WHERE object_type = 'relation' AND object_id = ?
              AND action IN ({','.join('?' for _ in PREPARER_ACTIONS)})
            ORDER BY id DESC LIMIT 1""",
        (relation_id, *PREPARER_ACTIONS),
    ).fetchone()
    preparer = prep["actor"] if prep else None
    preparer_username = None
    if preparer:
        found = conn.execute("SELECT username FROM app_user WHERE name = ? ORDER BY id LIMIT 1", (preparer,)).fetchone()
        preparer_username = found["username"] if found else preparer
    payload = json.loads(row["payload_json"] or "{}")
    notional = max(
        Decimal(str(payload.get("hedged", {}).get("notional", 0))),
        Decimal(str(payload.get("instrument", {}).get("notional", 0))),
    )
    threshold = money(approval_settings(conn)["dualThreshold"])
    required = 2 if threshold > 0 and notional >= threshold else 1
    version = int(row["version"] or 1)
    approvals = [r for r in conn.execute(
        "SELECT approver, decision, step, version FROM approval WHERE object_id = ? AND version = ? ORDER BY decided_at, id",
        (relation_id, version),
    ).fetchall() if r["approver"] != preparer_username]
    approved_by = [r["approver"] for r in approvals if r["decision"] == "approved"]
    return {
        "preparer": preparer,
        "preparerUsername": preparer_username,
        "preparerAction": prep["action"] if prep else None,
        "preparedAt": prep["created_at"] if prep else None,
        "fourEyes": bool(preparer),
        "selfApprovalBlocked": bool(preparer and user and preparer_username == user.get("username")),
        "approvedBy": approved_by,
        "approvedCount": len(approved_by),
        "requiredApprovals": required,
        "remainingApprovals": max(0, required - len(approved_by)),
        "dualApproval": required > 1,
        "threshold": float(threshold),
        "requiredRoles": ["reviewer", "admin"],
        "note": ("大额关系需 2 人审批，已批准 %d 人" % len(approved_by)) if required > 1
                else ("四眼原则：制单人不能审批自己提交的关系" if preparer else "未记录制单人"),
    }


def approval_matrix(threshold: float | None = None) -> list[dict]:
    threshold = float(DUAL_APPROVAL_THRESHOLD) if threshold is None else float(threshold)
    label = "大额关系审批（已关闭）" if threshold <= 0 else f"大额关系审批（≥{threshold / 10000:g}万元）"
    return [
        {"action": "新建/修改关系", "roles": ["accountant", "admin"], "review": True, "fourEyes": False, "approvals": 1},
        {"action": "审批/驳回指定关系", "roles": ["reviewer", "admin"], "review": False, "fourEyes": True, "approvals": 1},
        {"action": label, "roles": ["reviewer", "admin"], "review": False, "fourEyes": True, "approvals": 2},
        {"action": "复核指定备忘录", "roles": ["reviewer", "admin"], "review": False, "fourEyes": False, "approvals": 1},
        {"action": "复核会计凭证", "roles": ["reviewer", "admin"], "review": False, "fourEyes": False, "approvals": 1},
        {"action": "期末关账/重开", "roles": ["reviewer", "admin"], "review": False, "fourEyes": False, "approvals": 1},
    ]


def approve(conn: sqlite3.Connection, relation_id: str, user: dict, decision: str, comment: str = "") -> dict:
    if decision not in ("approved", "rejected"):
        raise ValueError("decision 只能是 approved 或 rejected")
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    if row["status"] != "pending":
        raise ValueError("只有待复核的关系可以审批")

    policy = approval_policy(conn, relation_id, user)
    if decision == "approved" and policy["selfApprovalBlocked"]:
        raise ValueError("四眼原则：制单人不能审批自己提交的关系，请由另一位复核人处理")
    if decision == "approved" and user["username"] in policy["approvedBy"]:
        raise ValueError("同一审批人不能重复审批，请由另一位复核人处理")

    blockers, warnings = inception_gate(conn, row)
    if decision == "approved" and blockers:
        raise ValueError("指定条件未通过：" + "；".join(blockers))

    approved = decision == "approved"
    next_step = policy["approvedCount"] + 1
    required = policy["requiredApprovals"]
    final = (not approved) or next_step >= required
    version = int(row["version"] or 1)
    conn.execute(
        """UPDATE hedge_relation
           SET status = ?, doc_status = ?, doc_complete = ?, updated_at = datetime('now')
           WHERE id = ?""",
        ("active" if approved and final else ("pending" if approved else "draft"),
         "reviewed" if approved and final else ("pending" if approved else "draft"),
         1 if approved and final else 0, relation_id),
    )
    conn.execute(
        """INSERT INTO approval (id, object_type, object_id, step, approver, decision, comment, version)
           VALUES (?, 'hedge_relation', ?, ?, ?, ?, ?, ?)""",
        (f"AP-{relation_id}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}", relation_id,
         next_step, user["username"], decision, comment, version),
    )
    if approved and not final:
        detail = f"审批通过（{next_step}/{required}）；等待另一位复核人"
    else:
        detail = comment or ("指定备忘录复核通过" if approved else "退回修改")
    if warnings:
        detail += "；提示：" + "；".join(warnings)
    add_audit(conn, user["name"], "审批通过" if approved else "审批驳回", relation_id, detail)
    conn.commit()
    return get_relation(conn, relation_id)


def report(conn: sqlite3.Connection, relation_id: str) -> dict:
    row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    if row is None:
        raise KeyError(relation_id)
    return build_report(_load_relation(row), _load_valuation(conn, relation_id), accounts=load_accounts())


def relation_lineage(conn: sqlite3.Connection, relation_id: str) -> dict:
    """数字血缘 + 审计包数据：关系、上游包、估值、测试、凭证、储备、文档、审计。"""
    import hashlib
    from . import audit

    relation = get_relation(conn, relation_id)
    rel_row = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    inst_row = conn.execute("SELECT * FROM instrument WHERE id = ?", (rel_row["instrument_id"],)).fetchone() if rel_row else None
    val_row = conn.execute(
        "SELECT * FROM valuation WHERE relation_id = ? AND is_primary = 1 ORDER BY as_of DESC LIMIT 1",
        (relation_id,),
    ).fetchone()
    ent_row = conn.execute("SELECT * FROM entity WHERE id = ?", (rel_row["entity_id"],)).fetchone() if rel_row else None
    test_rows = [dict(r) for r in conn.execute(
        "SELECT * FROM effectiveness_test WHERE relation_id = ? ORDER BY id", (relation_id,)
    ).fetchall()]
    entry_rows = [dict(r) for r in conn.execute(
        "SELECT * FROM journal_entry WHERE relation_id = ? ORDER BY id", (relation_id,)
    ).fetchall()]
    line_rows = [dict(r) for r in conn.execute(
        "SELECT l.* FROM journal_line l JOIN journal_entry e ON e.id = l.entry_id WHERE e.relation_id = ? ORDER BY l.entry_id, l.line_no",
        (relation_id,),
    ).fetchall()]
    reserve_raw = [dict(r) for r in conn.execute(
        "SELECT * FROM reserve_ledger WHERE relation_id = ? ORDER BY period", (relation_id,)
    ).fetchall()]
    snapshot = {
        "relation": dict(rel_row) if rel_row else None,
        "instrument": dict(inst_row) if inst_row else None,
        "valuation": dict(val_row) if val_row else None,
        "entity": dict(ent_row) if ent_row else None,
        "tests": test_rows,
        "journalEntries": entry_rows,
        "journalLines": line_rows,
        "reserveLedger": reserve_raw,
    }
    link_row = conn.execute("SELECT * FROM bundle_link WHERE relation_id = ?", (relation_id,)).fetchone()
    link = dict(link_row) if link_row else None

    upstream = []
    if link:
        for row in conn.execute(
            "SELECT * FROM upstream_bundle WHERE task_id = ? AND generation_id = ? ORDER BY bundle_type, imported_at",
            (link["task_id"], link["generation_id"]),
        ).fetchall():
            upstream.append({
                "id": row["id"], "bundleType": row["bundle_type"], "bundleId": row["bundle_id"],
                "producer": row["producer_node"], "status": row["status"],
                "sha256": row["payload_hash"], "size": len((row["payload_json"] or "").encode("utf-8")),
                "importedAt": row["imported_at"],
            })

    approval_rows = [dict(r) for r in conn.execute(
        "SELECT step, approver, decision, comment, decided_at FROM approval WHERE object_type = 'relation' AND object_id = ? ORDER BY step, decided_at",
        (relation_id,),
    ).fetchall()]
    approval_raw = [dict(r) for r in conn.execute(
        "SELECT * FROM approval WHERE object_type = 'relation' AND object_id = ? ORDER BY id", (relation_id,)
    ).fetchall()]
    attachment_raw = []
    for raw in conn.execute(
        "SELECT * FROM attachment WHERE object_type = 'relation' AND object_id = ? ORDER BY id", (relation_id,)
    ).fetchall():
        item = dict(raw)
        data = item.pop("data", None)
        item["data_base64"] = base64.b64encode(bytes(data)).decode("ascii") if data is not None else ""
        attachment_raw.append(item)
    snapshot["approvals"] = approval_raw
    snapshot["attachments"] = attachment_raw


    attachment_rows = [{
        "id": r["id"], "filename": r["filename"], "category": r["category"],
        "version": r["version"], "isFinal": bool(r["is_final"]),
        "contentType": r["content_type"], "size": r["size"], "sha256": r["sha256"],
        "uploadedBy": r["uploaded_by"], "createdAt": r["created_at"],
    } for r in conn.execute(
        "SELECT id, filename, category, version, is_final, content_type, size, sha256, uploaded_by, created_at FROM attachment WHERE object_type = 'relation' AND object_id = ? ORDER BY is_final DESC, created_at DESC",
        (relation_id,),
    ).fetchall()]

    audit_rows = [{
        "id": r["id"], "actor": r["actor"], "action": r["action"], "detail": r["detail"] or "",
        "createdAt": r["created_at"], "prevHash": r["prev_hash"], "hash": r["hash"],
    } for r in conn.execute(
        "SELECT id, actor, action, detail, created_at, prev_hash, hash FROM audit_log WHERE object_type = 'relation' AND object_id = ? ORDER BY id",
        (relation_id,),
    ).fetchall()]

    reserve_rows = [{
        "period": r["period"], "opening": r["opening_cents"] / 100,
        "additions": r["additions_cents"] / 100, "reclassified": r["reclassified_cents"] / 100,
        "closing": r["closing_cents"] / 100,
    } for r in conn.execute(
        "SELECT period, opening_cents, additions_cents, reclassified_cents, closing_cents FROM reserve_ledger WHERE relation_id = ? ORDER BY period",
        (relation_id,),
    ).fetchall()]

    disclosure = []
    valuation_row = conn.execute(
        "SELECT as_of FROM valuation WHERE relation_id = ? AND is_primary = 1 ORDER BY as_of DESC LIMIT 1",
        (relation_id,),
    ).fetchone()
    if valuation_row:
        period = str(valuation_row["as_of"])[:7]
        disclosure = [{
            "code": r["code"], "label": r["label"], "standard": r["standard"],
            "value": r["value_text"], "checked": bool(r["checked"]), "source": r["source"],
        } for r in conn.execute(
            "SELECT code, label, standard, value_text, checked, source FROM disclosure_item WHERE period = ? ORDER BY code",
            (period,),
        ).fetchall()]

    integrity = audit.verify(conn)
    package = {
        "schemaVersion": "1.0",
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "relationId": relation_id,
        "relation": {
            "id": relation["id"], "name": relation["name"], "entity": relation["entity"],
            "type": relation["type"], "typeLabel": relation["typeLabel"], "status": relation["status"],
            "ratio": relation["ratio"], "designatedAt": relation["designatedAt"],
            "method": relation["method"], "objective": relation["objective"], "strategy": relation["strategy"],
            "docStatus": relation["docStatus"], "valuation": relation["valuation"],
            "tests": relation["tests"], "entries": relation["entries"],
            "reserveRoll": relation.get("reserveRoll"),
        },
        "bundleLink": link,
        "upstreamBundles": upstream,
        "approvals": approval_rows,
        "attachments": attachment_rows,
        "audit": audit_rows,
        "auditIntegrity": integrity,
        "reserveLedger": reserve_rows,
        "disclosure": disclosure,
        "snapshot": snapshot,
    }
    body = json.dumps({k: v for k, v in package.items() if k not in ("generatedAt", "packageHash")},
                      ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    package["packageHash"] = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return package


def _period_snapshot_key(window: dict) -> str:
    return f"periodAuditSnapshot:{window['start']}:{window['end']}"


def _load_period_snapshot(conn: sqlite3.Connection, window: dict) -> dict | None:
    value = db.app_meta(conn, _period_snapshot_key(window))
    return value if isinstance(value, dict) else None


def _save_period_snapshot(conn: sqlite3.Connection, window: dict, package: dict) -> None:
    conn.execute(
        """INSERT INTO app_meta (key, value) VALUES (?, ?)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
        (_period_snapshot_key(window), json.dumps(package, ensure_ascii=False)),
    )


def _delete_period_snapshots_for_months(conn: sqlite3.Connection, months: list[str]) -> None:
    from .reporting import window_months

    rows = conn.execute("SELECT key FROM app_meta WHERE key LIKE 'periodAuditSnapshot:%'").fetchall()
    reopened = set(months)
    for row in rows:
        key = row["key"] if isinstance(row, sqlite3.Row) else row[0]
        parts = key.split(":")
        if len(parts) != 3:
            continue
        try:
            covered = set(window_months({"startMonth": parts[1][:7], "endMonth": parts[2][:7]}))
        except Exception:
            continue
        if covered & reopened:
            conn.execute("DELETE FROM app_meta WHERE key = ?", (key,))


def _build_audit_package(conn: sqlite3.Connection, scope: str, user: dict | None) -> dict:
    """Build a period-scoped audit package without reading a saved snapshot."""
    import hashlib
    from . import audit

    if scope not in ("period", "group"):
        raise ValueError("scope 只能是 period 或 group")
    meta = db.app_meta(conn, "meta") or {}
    window = reporting_window(conn)
    period = window["period"]
    selected_rows = []
    for row in _relation_rows(conn, _scope_for(conn, user)):
        try:
            val = _load_valuation(conn, row["id"])
        except Exception:
            continue
        if window["start"] <= val.as_of.isoformat() <= window["end"]:
            selected_rows.append(row)
    relations = [relation_lineage(conn, row["id"]) for row in selected_rows]
    period_relations = [relation_dict(conn, row) for row in selected_rows]
    data = bootstrap(conn, user)
    audit_rows = [a for a in audit_log(conn) if
                  window["startMonth"] <= str(a.get("time") or "")[:7] <= window["endMonth"]]
    package = {
        "schemaVersion": "1.0",
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "scope": scope,
        "period": period,
        "periodLabel": window["label"],
        "periodStart": window["start"],
        "periodEnd": window["end"],
        "meta": meta,
        "relations": relations,
        "closing": data.get("closing"),
        "quality": data.get("quality"),
        "gl": data.get("gl"),
        "disclosure": _disclosure(conn, period_relations, period),
        "consolidation": data.get("consolidation"),
        "eliminations": (data.get("consolidation") or {}).get("eliminations", []),
        "suggestions": (data.get("consolidation") or {}).get("suggestions", []),
        "periods": data.get("periods"),
        "audit": audit_rows,
        "auditIntegrity": audit.verify(conn),
    }
    body = json.dumps({k: v for k, v in package.items() if k not in ("generatedAt", "packageHash")},
                      ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    package["packageHash"] = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return package


def audit_package(conn: sqlite3.Connection, scope: str = "period", user: dict | None = None) -> dict:
    """期间审计包读取关账时保存的同一份结果；集团包按当前范围即时生成。"""
    if scope not in ("period", "group"):
        raise ValueError("scope 只能是 period 或 group")
    if scope == "period":
        saved = _load_period_snapshot(conn, reporting_window(conn))
        if saved is not None:
            return saved
    return _build_audit_package(conn, scope, user)


def period_export_dataset(conn: sqlite3.Connection, user: dict | None = None) -> dict:
    """Word/Excel/JSON 共用：同一期间关系、披露项和主体范围的导出数据。"""
    package = audit_package(conn, "period", user)
    return {
        "meta": package.get("meta") or {},
        "period": package.get("period"),
        "periodLabel": package.get("periodLabel"),
        "periodStart": package.get("periodStart"),
        "periodEnd": package.get("periodEnd"),
        "disclosure": package.get("disclosure") or [],
        "relations": [(item.get("relation") or {}) for item in package.get("relations", [])],
        "consolidation": package.get("consolidation") or {},
        "closing": package.get("closing") or {},
        "disclosureSourceRelations": [item.get("relationId") for item in package.get("relations", [])],
    }


def audit_zip(conn: sqlite3.Connection, scope: str = "period", user: dict | None = None,
              relation_id: str | None = None) -> bytes:
    """把审计包、披露文件、关系备忘录和清单打包成 ZIP。"""
    from io import BytesIO
    from zipfile import ZIP_DEFLATED, ZipFile

    if relation_id:
        package = relation_lineage(conn, relation_id)
        manifest = {
            "schemaVersion": "1.0", "kind": "relation-audit", "relationId": relation_id,
            "generatedAt": datetime.now().isoformat(timespec="seconds"),
            "packageHash": package.get("packageHash"), "files": [],
        }
    else:
        package = audit_package(conn, scope, user)
        manifest = {
            "schemaVersion": "1.0", "kind": f"{scope}-audit", "scope": scope,
            "period": package.get("period"), "generatedAt": datetime.now().isoformat(timespec="seconds"),
            "packageHash": package.get("packageHash"), "files": [],
        }
    out = BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as zf:
        if relation_id:
            name = f"audit-package-{relation_id}.json"
            zf.writestr(name, json.dumps(package, ensure_ascii=False, indent=2))
            manifest["files"].append(name)
            try:
                from . import documents
                memo = documents.build_memo(conn, relation_id)
                memo_name = f"{relation_id}-memo.md"
                zf.writestr(memo_name, memo["markdown"])
                manifest["files"].append(memo_name)
                docx_name = f"{relation_id}-memo.docx"
                zf.writestr(docx_name, documents.build_memo_docx(conn, relation_id))
                manifest["files"].append(docx_name)
            except Exception as exc:
                manifest["memoSkipped"] = str(exc)
        else:
            name = f"{scope}-audit.json"
            zf.writestr(name, json.dumps(package, ensure_ascii=False, indent=2))
            manifest["files"].append(name)
            try:
                from . import disclosure_export
                xlsx_name = "disclosure.xlsx"
                zf.writestr(xlsx_name, disclosure_export.xlsx(conn, user))
                manifest["files"].append(xlsx_name)
                docx_name = "disclosure.docx"
                zf.writestr(docx_name, disclosure_export.docx(conn, user))
                manifest["files"].append(docx_name)
            except Exception as exc:
                manifest["disclosureSkipped"] = str(exc)
        readme = (
            "套期会计审计包\n"
            f"范围：{'关系 ' + relation_id if relation_id else scope}\n"
            f"期间：{package.get('relation', {}).get('period') or package.get('period', '')}\n"
            f"包哈希：{package.get('packageHash') or package.get('packageHash', '')}\n"
            "请同时核对 manifest.json 中的文件清单和审计链校验结果。\n"
        )
        zf.writestr("README.txt", readme)
        manifest["files"].append("README.txt")
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    if user:
        filename = (f"audit-package-{relation_id}.zip" if relation_id else f"{scope}-audit.zip")
        register_audit_package(conn, package, "relation" if relation_id else scope, user, filename)
    return out.getvalue()


def _audit_package_hash(package: dict) -> str:
    import hashlib
    body = json.dumps({k: v for k, v in package.items() if k not in ("generatedAt", "packageHash")},
                      ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def register_audit_package(conn: sqlite3.Connection, package: dict, package_type: str,
                           user: dict, filename: str = "") -> dict:
    """把审计包哈希写入独立存证表；不改变包内容。"""
    from . import audit

    package_hash = package.get("packageHash")
    if not package_hash:
        raise ValueError("审计包缺少 packageHash，不能登记")
    row = conn.execute(
        "SELECT id, created_at FROM audit_package_registry WHERE package_hash = ? ORDER BY id LIMIT 1",
        (package_hash,),
    ).fetchone()
    if row:
        return {"id": row["id"], "packageHash": package_hash, "alreadyRegistered": True}
    record_id = f"APR-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    relation = package.get("relation") or {}
    conn.execute(
        """INSERT INTO audit_package_registry
           (id, package_hash, package_type, scope, period, relation_id, filename, created_by)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (record_id, package_hash, package_type, package.get("scope"),
         package.get("period") or relation.get("period"), package.get("relationId") or relation.get("id"),
         filename, user["name"]),
    )
    audit.append(conn, user["name"], "登记审计包哈希", "audit_package", package_hash,
                 f"{package_type}，{filename or '未命名'}，{package_hash[:16]}")
    conn.commit()
    return {"id": record_id, "packageHash": package_hash, "packageType": package_type,
            "createdAt": datetime.now().isoformat(timespec="seconds"), "alreadyRegistered": False}


def audit_registry(conn: sqlite3.Connection, limit: int = 50) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM audit_package_registry ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)
    ).fetchall()
    return [{"id": r["id"], "packageHash": r["package_hash"], "packageType": r["package_type"],
             "scope": r["scope"], "period": r["period"], "relationId": r["relation_id"],
             "filename": r["filename"], "createdBy": r["created_by"], "createdAt": r["created_at"]}
            for r in rows]


def verify_audit_package(package: dict, conn: sqlite3.Connection | None = None) -> dict:
    errors = []
    expected = package.get("packageHash") if isinstance(package, dict) else None
    computed = _audit_package_hash(package) if isinstance(package, dict) else None
    if not expected:
        errors.append("缺少 packageHash")
    elif expected != computed:
        errors.append("packageHash 与内容不一致")
    integrity = package.get("auditIntegrity") if isinstance(package, dict) else None
    if not isinstance(integrity, dict) or not integrity.get("ok"):
        errors.append("审计链校验未通过")
    relations = package.get("relations", []) if isinstance(package, dict) else []
    checked = 0
    for relation in relations:
        if isinstance(relation, dict) and relation.get("packageHash"):
            checked += 1
            if relation["packageHash"] != _audit_package_hash(relation):
                errors.append(f"关系 {relation.get('relationId', '')} 的 packageHash 不一致")
    registry_matches = 0
    if conn is not None and expected:
        registry_matches = conn.execute(
            "SELECT COUNT(*) FROM audit_package_registry WHERE package_hash = ?", (expected,)
        ).fetchone()[0]
    if conn is not None and registry_matches == 0:
        errors.append("该 packageHash 尚未在审计包存证表中登记")
    return {
        "ok": not errors,
        "kind": package.get("scope", "relation") if isinstance(package, dict) else "unknown",
        "period": package.get("period") if isinstance(package, dict) else None,
        "packageHash": expected,
        "computedHash": computed,
        "relationsChecked": checked,
        "auditIntegrity": integrity,
        "registryMatches": registry_matches,
        "errors": errors,
        "message": "审计包校验通过" if not errors else "；".join(errors),
    }


def verify_audit_zip(payload: bytes, conn: sqlite3.Connection | None = None) -> dict:
    from io import BytesIO
    from zipfile import ZipFile

    errors = []
    with ZipFile(BytesIO(payload)) as zf:
        names = set(zf.namelist())
        if "manifest.json" not in names:
            raise ValueError("ZIP 缺少 manifest.json")
        manifest = json.loads(zf.read("manifest.json"))
        package_name = next((n for n in names if n.endswith(".json") and n != "manifest.json"), None)
        if package_name is None:
            raise ValueError("ZIP 中没有审计包 JSON")
        package = json.loads(zf.read(package_name))
        result = verify_audit_package(package, conn)
        if manifest.get("packageHash") and manifest["packageHash"] != result.get("packageHash"):
            errors.append("manifest 中的 packageHash 与包内不一致")
        missing = [f for f in manifest.get("files", []) if f not in names]
        if missing:
            errors.append("ZIP 缺少文件：" + "、".join(missing))
        result["zip"] = {"manifest": manifest, "packageFile": package_name,
                         "files": sorted(names), "missingFiles": missing}
        if errors:
            result["ok"] = False
            result["errors"] = result.get("errors", []) + errors
            result["message"] = "；".join(result["errors"])
        return result


def verify_audit_upload(payload: bytes, conn: sqlite3.Connection | None = None) -> dict:
    if payload[:2] == b"PK":
        return verify_audit_zip(payload, conn)
    try:
        package = json.loads(payload.decode("utf-8"))
    except Exception as exc:
        raise ValueError("文件不是 ZIP 或合法审计包 JSON") from exc
    return verify_audit_package(package)


def audit_entity_packages(conn: sqlite3.Connection, scope: str = "group",
                          user: dict | None = None) -> dict:
    """把集团/期间审计包按主体拆分，生成每个主体的独立审计包。"""
    full = audit_package(conn, scope, user)
    cons = full.get("consolidation") or {}
    entities = cons.get("entities") or []
    packages = []
    for entity in entities:
        relation_items = [r for r in full.get("relations", [])
                          if (r.get("relation") or {}).get("entity") == entity.get("name")]
        relation_ids = {r.get("relationId") for r in relation_items}
        sub_cons = dict(cons)
        sub_cons["entities"] = [entity]
        sub_cons["summary"] = {
            "entities": 1, "relations": entity.get("relations", 0), "active": entity.get("active", 0),
            "reserve": entity.get("reserve", 0), "ineffective": entity.get("ineffective", 0),
        }
        sub_cons["eliminations"] = [
            e for e in full.get("eliminations", [])
            if e.get("fromEntityId") == entity.get("id") or e.get("toEntityId") == entity.get("id")
        ]
        sub_cons["suggestions"] = [
            s for s in full.get("suggestions", [])
            if s.get("fromEntityId") == entity.get("id") or s.get("toEntityId") == entity.get("id")
        ]
        package = {
            "schemaVersion": "1.0", "scope": "entity", "entity": entity,
            "period": full.get("period"), "meta": full.get("meta"),
            "relations": relation_items,
            "consolidation": sub_cons,
            "eliminations": sub_cons["eliminations"],
            "suggestions": sub_cons["suggestions"],
            "audit": [a for a in full.get("audit", [])
                      if a.get("target") in relation_ids or a.get("target") == entity.get("id")],
            "auditIntegrity": full.get("auditIntegrity"),
            "quality": full.get("quality"), "closing": full.get("closing"),
            "gl": full.get("gl"), "disclosure": full.get("disclosure"),
            "periods": full.get("periods"),
            "generatedAt": full.get("generatedAt"),
        }
        package.pop("packageHash", None)
        package["packageHash"] = _audit_package_hash(package)
        packages.append({
            "entityId": entity.get("id"), "entityName": entity.get("name"),
            "packageHash": package["packageHash"], "package": package,
        })
    return {"period": full.get("period"), "scope": scope, "groupPackageHash": full.get("packageHash"),
            "groupPackage": full, "entities": packages}


def audit_zip_by_entity(conn: sqlite3.Connection, scope: str = "group",
                        user: dict | None = None) -> bytes:
    """按主体拆分的审计包 ZIP：集团包 + 每个主体一个子包 + 清单。"""
    from io import BytesIO
    from zipfile import ZIP_DEFLATED, ZipFile

    split = audit_entity_packages(conn, scope, user)
    manifest = {
        "schemaVersion": "1.0", "kind": "split-audit", "scope": scope,
        "period": split["period"], "groupPackageHash": split["groupPackageHash"],
        "generatedAt": datetime.now().isoformat(timespec="seconds"), "entities": [],
    }
    out = BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as zf:
        zf.writestr("group-audit.json", json.dumps(split["groupPackage"], ensure_ascii=False, indent=2))
        manifest["groupFile"] = "group-audit.json"
        for item in split["entities"]:
            name = f"entities/{item['entityId']}/audit.json"
            zf.writestr(name, json.dumps(item["package"], ensure_ascii=False, indent=2))
            manifest["entities"].append({"entityId": item["entityId"], "entityName": item["entityName"],
                                         "packageHash": item["packageHash"], "file": name})
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        zf.writestr("README.txt",
                    f"审计包按主体拆分\n范围：{scope}\n期间：{split['period']}\n"
                    "请核对 manifest.json 中每个主体的 packageHash。\n")
    if user:
        register_audit_package(conn, split["groupPackage"], f"{scope}-split-group", user,
                               f"{scope}-audit-by-entity.zip")
        for item in split["entities"]:
            register_audit_package(conn, item["package"], "entity-split", user,
                                   f"entities/{item['entityId']}/audit.json")
    return out.getvalue()


def _read_audit_upload(payload: bytes) -> tuple[dict, dict | None]:
    from io import BytesIO
    from zipfile import ZipFile

    if payload[:2] == b"PK":
        with ZipFile(BytesIO(payload)) as zf:
            names = set(zf.namelist())
            if "manifest.json" not in names:
                raise ValueError("ZIP 缺少 manifest.json")
            manifest = json.loads(zf.read("manifest.json"))
            package_name = next((n for n in names if n.endswith(".json") and n != "manifest.json"), None)
            if package_name is None:
                raise ValueError("ZIP 中没有审计包 JSON")
            return json.loads(zf.read(package_name)), manifest
    try:
        package = json.loads(payload.decode("utf-8"))
    except Exception as exc:
        raise ValueError("文件不是 ZIP 或合法审计包 JSON") from exc
    if not isinstance(package, dict):
        raise ValueError("审计包 JSON 格式不正确")
    return package, None


def import_audit_package(conn: sqlite3.Connection, payload: bytes, filename: str, user: dict) -> dict:
    """校验并归档审计包；不覆盖当前账面数据，只保留可追溯证据。"""
    from . import audit

    verification = verify_audit_upload(payload)
    if not verification.get("ok"):
        raise ValueError("审计包校验失败：" + "；".join(verification.get("errors", [])))
    package, manifest = _read_audit_upload(payload)
    package_hash = package.get("packageHash")
    existing = conn.execute("SELECT id FROM audit_archive WHERE package_hash = ?", (package_hash,)).fetchone()
    registry_matches = conn.execute(
        "SELECT COUNT(*) FROM audit_package_registry WHERE package_hash = ?", (package_hash,)
    ).fetchone()[0]
    if existing:
        return {"archiveId": existing["id"], "packageHash": package_hash, "duplicate": True,
                "verified": True, "registryMatches": registry_matches}
    archive_id = f"AA-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    relation = package.get("relation") or {}
    package_type = package.get("scope") or ("relation" if package.get("relationId") else "unknown")
    conn.execute(
        """INSERT INTO audit_archive
           (id, package_hash, package_type, scope, period, relation_id, filename,
            package_json, manifest_json, imported_by)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (archive_id, package_hash, package_type, package.get("scope"),
         package.get("period") or relation.get("period"), package.get("relationId") or relation.get("id"),
         filename, json.dumps(package, ensure_ascii=False), json.dumps(manifest, ensure_ascii=False) if manifest else None,
         user["name"]),
    )
    audit.append(conn, user["name"], "导入审计包", "audit_archive", archive_id,
                 f"{filename}，{package_hash[:16]}，关系 {len(package.get('relations', []))} 条")
    conn.commit()
    return {"archiveId": archive_id, "packageHash": package_hash, "duplicate": False, "verified": True,
            "registryMatches": registry_matches, "packageType": package_type,
            "relations": len(package.get("relations", [])),
            "auditRows": len(package.get("audit", []))}


def audit_archives(conn: sqlite3.Connection, limit: int = 50) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM audit_archive ORDER BY imported_at DESC, id DESC LIMIT ?", (limit,)
    ).fetchall()
    return [{"id": r["id"], "packageHash": r["package_hash"], "packageType": r["package_type"],
             "scope": r["scope"], "period": r["period"], "relationId": r["relation_id"],
             "filename": r["filename"], "importedBy": r["imported_by"], "importedAt": r["imported_at"]}
            for r in rows]


def get_audit_archive(conn: sqlite3.Connection, archive_id: str) -> dict:
    row = conn.execute("SELECT * FROM audit_archive WHERE id = ?", (archive_id,)).fetchone()
    if row is None:
        raise KeyError(archive_id)
    return {"id": row["id"], "packageHash": row["package_hash"],
            "package": json.loads(row["package_json"]),
            "manifest": json.loads(row["manifest_json"]) if row["manifest_json"] else None,
            "filename": row["filename"], "importedBy": row["imported_by"], "importedAt": row["imported_at"]}


def _restore_differences(conn: sqlite3.Connection, relation_id: str, snapshot: dict) -> list[dict]:
    def norm(value):
        if value is None:
            return None
        if isinstance(value, (int, float)):
            try:
                return round(float(value), 2)
            except Exception:
                return value
        return str(value)

    def compare(field, current, package):
        if norm(current) != norm(package):
            return {"field": field, "current": current, "package": package}
        return None

    diffs = []
    current = conn.execute("SELECT * FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone()
    source = snapshot.get("relation") or {}
    if current:
        for field in ("name", "type", "status", "ratio", "designated_on", "method", "risk", "pair",
                      "doc_status", "version", "rule_pack"):
            item = compare(field, current[field] if field in current.keys() else None, source.get(field))
            if item:
                diffs.append(item)
    current_inst = conn.execute(
        "SELECT * FROM instrument WHERE id = ?", (current["instrument_id"],)
    ).fetchone() if current else None
    inst = snapshot.get("instrument") or {}
    if current_inst and inst:
        for field in ("kind", "notional", "currency", "start_date", "end_date", "counterparty", "credit_rating"):
            item = compare(f"instrument.{field}", current_inst[field] if field in current_inst.keys() else None, inst.get(field))
            if item:
                diffs.append(item)
    current_val = conn.execute(
        "SELECT * FROM valuation WHERE relation_id = ? AND is_primary = 1 ORDER BY as_of DESC LIMIT 1",
        (relation_id,),
    ).fetchone()
    val = snapshot.get("valuation") or {}
    if current_val and val:
        for field in ("as_of", "instrument_fv", "hedged_pv", "spot_component", "source"):
            item = compare(f"valuation.{field}", current_val[field] if field in current_val.keys() else None, val.get(field))
            if item:
                diffs.append(item)
    return diffs


def restore_audit_package(conn: sqlite3.Connection, package: dict, user: dict, apply: bool = False,
                          relation_ids: list[str] | None = None, archive_id: str | None = None) -> dict:
    """只创建目标库中不存在的关系/工具/估值；不覆盖已有业务数据。"""
    from . import audit

    selected = set(relation_ids or [])
    items = []
    for item in package.get("relations", []):
        if selected and item.get("relationId") not in selected:
            continue
        relation_id = item.get("relationId")
        snapshot = item.get("snapshot")
        exists = conn.execute("SELECT 1 FROM hedge_relation WHERE id = ?", (relation_id,)).fetchone() is not None
        if not snapshot:
            action = "unsupported"
        elif exists:
            action = "skip"
        else:
            action = "create"
        differences = _restore_differences(conn, relation_id, snapshot) if exists and snapshot else []
        items.append({"relationId": relation_id, "action": action,
                      "entity": (item.get("relation") or {}).get("entity"),
                      "hasSnapshot": bool(snapshot), "differences": differences})
    summary = {
        "total": len(items),
        "create": sum(1 for i in items if i["action"] == "create"),
        "skip": sum(1 for i in items if i["action"] == "skip"),
        "unsupported": sum(1 for i in items if i["action"] == "unsupported"),
        "withDifferences": sum(1 for i in items if i.get("differences")),
    }
    if not apply:
        return {"mode": "preview", "items": items, "summary": summary}

    created = []
    counts = {"tests": 0, "entries": 0, "journalLines": 0, "reserveRows": 0,
              "attachments": 0, "approvals": 0}
    for item in items:
        if item["action"] != "create":
            continue
        relation_id = item["relationId"]
        source = next((x for x in package.get("relations", []) if x.get("relationId") == relation_id), {})
        snapshot = source.get("snapshot") or {}
        relation = snapshot.get("relation")
        if not relation:
            continue
        entity = snapshot.get("entity") or {}
        entity_id = relation.get("entity_id") or entity.get("id")
        if entity_id and conn.execute("SELECT 1 FROM entity WHERE id = ?", (entity_id,)).fetchone() is None:
            conn.execute(
                "INSERT OR IGNORE INTO entity (id, name, parent_id, functional_currency) VALUES (?, ?, ?, ?)",
                (entity_id, entity.get("name") or relation.get("entity") or entity_id,
                 entity.get("parent_id") if entity.get("parent_id") and conn.execute(
                     "SELECT 1 FROM entity WHERE id = ?", (entity.get("parent_id"),)).fetchone() else None,
                 entity.get("functional_currency") or "CNY"),
            )
        instrument = snapshot.get("instrument") or {}
        instrument_id = relation.get("instrument_id")
        if instrument_id and instrument and conn.execute(
            "SELECT 1 FROM instrument WHERE id = ?", (instrument_id,)
        ).fetchone() is None:
            conn.execute(
                """INSERT INTO instrument
                   (id, ref, kind, notional, currency, start_date, end_date, counterparty,
                    credit_rating, is_derivative, is_written_option, description)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (instrument["id"], instrument["ref"], instrument["kind"], instrument["notional"],
                 instrument["currency"], instrument["start_date"], instrument["end_date"],
                 instrument.get("counterparty") or "", instrument.get("credit_rating") or "AA",
                 instrument.get("is_derivative", 1), instrument.get("is_written_option", 0),
                 instrument.get("description") or ""),
            )
        exposure_id = relation.get("exposure_id")
        if exposure_id and conn.execute("SELECT 1 FROM exposure WHERE id = ?", (exposure_id,)).fetchone() is None:
            exposure_id = None
        conn.execute(
            """INSERT INTO hedge_relation
               (id, name, entity_id, type, status, exposure_id, instrument_id, ratio, designated_on,
                method, risk, pair, objective, strategy, ineffective_reason, ratio_basis,
                payload_json, display_json, doc_complete, doc_status, version, rule_pack,
                created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (relation_id, relation.get("name"), entity_id, relation.get("type"),
             relation.get("status") or "pending", exposure_id, instrument_id, relation.get("ratio"),
             relation.get("designated_on"), relation.get("method") or "", relation.get("risk"),
             relation.get("pair"), relation.get("objective") or "", relation.get("strategy") or "",
             relation.get("ineffective_reason") or "", relation.get("ratio_basis") or "",
             relation.get("payload_json") or "{}", relation.get("display_json") or "{}",
             relation.get("doc_complete", 0), relation.get("doc_status") or "pending",
             relation.get("version") or 1, relation.get("rule_pack") or "CAS24-2017",
             relation.get("created_at"), relation.get("updated_at")),
        )
        valuation = snapshot.get("valuation") or {}
        if valuation:
            existing_val = conn.execute(
                "SELECT 1 FROM valuation WHERE relation_id = ? AND as_of = ? AND source = ?",
                (relation_id, valuation.get("as_of"), valuation.get("source") or "系统快照"),
            ).fetchone()
            if existing_val is None:
                conn.execute(
                    """INSERT INTO valuation
                       (id, relation_id, as_of, instrument_fv, hedged_pv, spot_component, model,
                        curve_version, assumptions_json, source, is_primary)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (valuation.get("id") or f"RESTORE-V-{relation_id}", relation_id, valuation.get("as_of"),
                     valuation.get("instrument_fv"), valuation.get("hedged_pv"),
                     valuation.get("spot_component"), valuation.get("model") or "forward_dcf",
                     valuation.get("curve_version"), valuation.get("assumptions_json"),
                     valuation.get("source") or "系统快照", valuation.get("is_primary", 1)),
                )
        for test in snapshot.get("tests", []):
            conn.execute(
                """INSERT OR IGNORE INTO effectiveness_test
                   (id, relation_id, test_date, method, economic_ok, credit_ok, ratio_ok,
                    offset_ratio, r2, ineffective, conclusion, label, notes, tested_by, reviewed_by, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (test.get("id"), relation_id, test.get("test_date"), test.get("method"),
                 test.get("economic_ok"), test.get("credit_ok"), test.get("ratio_ok"),
                 test.get("offset_ratio"), test.get("r2"), test.get("ineffective"),
                 test.get("conclusion"), test.get("label"), test.get("notes"),
                 test.get("tested_by"), test.get("reviewed_by"), test.get("created_at")),
            )
            counts["tests"] += 1
        for entry in snapshot.get("journalEntries", []):
            conn.execute(
                """INSERT OR IGNORE INTO journal_entry
                   (id, relation_id, period, entry_date, no, entry_type, summary, status,
                    version, source_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (entry.get("id"), relation_id, entry.get("period"), entry.get("entry_date"),
                 entry.get("no"), entry.get("entry_type") or "period", entry.get("summary"),
                 entry.get("status") or "draft", entry.get("version") or 1,
                 entry.get("source_json"), entry.get("created_at")),
            )
            counts["entries"] += 1
        for line in snapshot.get("journalLines", []):
            conn.execute(
                """INSERT OR IGNORE INTO journal_line
                   (id, entry_id, line_no, account_code, account_name, debit, credit)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (line.get("id"), line.get("entry_id"), line.get("line_no"), line.get("account_code"),
                 line.get("account_name"), line.get("debit"), line.get("credit")),
            )
            counts["journalLines"] += 1
        for reserve in snapshot.get("reserveLedger", []):
            conn.execute(
                """INSERT OR IGNORE INTO reserve_ledger
                   (id, relation_id, period, opening_cents, additions_cents,
                    reclassified_cents, closing_cents, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (reserve.get("id"), relation_id, reserve.get("period"), reserve.get("opening_cents"),
                 reserve.get("additions_cents"), reserve.get("reclassified_cents"),
                 reserve.get("closing_cents"), reserve.get("created_at")),
            )
            counts["reserveRows"] += 1
        for attachment in snapshot.get("attachments", []):
            try:
                data = base64.b64decode(attachment.get("data_base64") or "", validate=True)
            except Exception:
                continue
            conn.execute(
                """INSERT OR IGNORE INTO attachment
                   (id, object_type, object_id, filename, category, version, is_final,
                    content_type, size, sha256, uploaded_by, created_at, data)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (attachment.get("id"), "relation", relation_id, attachment.get("filename"),
                 attachment.get("category") or "other", attachment.get("version") or 1,
                 attachment.get("is_final") or 0, attachment.get("content_type") or "application/octet-stream",
                 attachment.get("size") or len(data), attachment.get("sha256"),
                 attachment.get("uploaded_by") or user["name"], attachment.get("created_at"), data),
            )
            counts["attachments"] += 1
        for approval in snapshot.get("approvals", []):
            conn.execute(
                """INSERT OR IGNORE INTO approval
                   (id, object_type, object_id, step, approver, decision, comment, version, decided_at)
                   VALUES (?, 'relation', ?, ?, ?, ?, ?, ?, ?)""",
                (approval.get("id"), relation_id, approval.get("step"), approval.get("approver"),
                 approval.get("decision"), approval.get("comment"), approval.get("version") or 1,
                 approval.get("decided_at")),
            )
            counts["approvals"] += 1
        created.append(relation_id)
        audit.append(conn, user["name"], "恢复审计包业务数据", "hedge_relation", relation_id,
                     "从审计包快照恢复关系/工具/估值/测试/凭证/储备/附件/审批，仅创建缺失记录")
    record_id = f"ARR-{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    conn.execute(
        """INSERT INTO audit_restore_record
           (id, archive_id, package_hash, period, created_by, relations, tests, entries,
            journal_lines, reserve_rows, attachments, approvals, note)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (record_id, archive_id, package.get("packageHash"), package.get("period"), user["name"],
         len(created), counts["tests"], counts["entries"], counts["journalLines"], counts["reserveRows"],
         counts["attachments"], counts["approvals"], ""),
    )
    conn.commit()
    return {"mode": "apply", "items": items, "created": created, "restoreRecordId": record_id,
            "createdDetails": counts,
            "summary": {**summary, "created": len(created), **counts}}


def restore_audit_archive(conn: sqlite3.Connection, archive_id: str, user: dict, apply: bool = False,
                          relation_ids: list[str] | None = None) -> dict:
    archive = get_audit_archive(conn, archive_id)
    result = restore_audit_package(conn, archive["package"], user, apply, relation_ids, archive_id)
    result["archiveId"] = archive_id
    return result


def audit_restore_records(conn: sqlite3.Connection, limit: int = 100, archive_id: str | None = None,
                          period: str | None = None, created_by: str | None = None,
                          date_from: str | None = None, date_to: str | None = None) -> list[dict]:
    clauses = []
    params = []
    if archive_id:
        clauses.append("archive_id = ?"); params.append(archive_id)
    if period:
        clauses.append("period = ?"); params.append(period)
    if created_by:
        clauses.append("created_by = ?"); params.append(created_by)
    if date_from:
        clauses.append("created_at >= ?"); params.append(date_from)
    if date_to:
        clauses.append("created_at <= ?"); params.append(date_to + " 23:59:59")
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM audit_restore_record{where} ORDER BY created_at DESC, id DESC LIMIT ?",
        (*params, limit),
    ).fetchall()
    return [{"id": r["id"], "archiveId": r["archive_id"], "packageHash": r["package_hash"],
             "period": r["period"], "createdBy": r["created_by"], "createdAt": r["created_at"],
             "relations": r["relations"], "tests": r["tests"], "entries": r["entries"],
             "journalLines": r["journal_lines"], "reserveRows": r["reserve_rows"],
             "attachments": r["attachments"], "approvals": r["approvals"], "note": r["note"] or ""}
            for r in rows]


def audit_log(conn: sqlite3.Connection) -> list[dict]:
    return [
        {"time": r["created_at"], "user": r["actor"], "action": r["action"],
         "target": r["object_id"], "detail": r["detail"] or ""}
        for r in conn.execute("SELECT * FROM audit_log ORDER BY created_at DESC, id DESC").fetchall()
    ]
