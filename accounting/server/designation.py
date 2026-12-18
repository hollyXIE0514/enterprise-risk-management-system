"""套期类型与有效性方法推荐。只给建议和理由，最终仍由会计判断。"""

from __future__ import annotations

import sqlite3

TYPE_LABELS = {
    "fair_value": "公允价值套期",
    "cash_flow": "现金流量套期",
    "net_investment": "境外经营净投资套期",
}
METHOD_LABELS = {
    "dollar_offset": "美元抵销法",
    "regression": "回归分析法",
    "hypothetical_derivative": "假设衍生品法",
}
RISK_LABELS = {"fx": "外汇风险", "interest_rate": "利率风险", "commodity": "商品价格风险"}


def _type_for(exposure: sqlite3.Row) -> tuple[str, list[str], list[str]]:
    kind = (exposure["kind"] or "").lower()
    risk = (exposure["risk"] or "").lower()
    desc = exposure["description"] or ""
    rationale: list[str] = []
    cautions: list[str] = []

    if kind in ("net_investment", "net investment"):
        rationale.append("被套期项目是境外经营净投资，适用净投资套期。")
        return "net_investment", rationale, cautions
    if kind == "forecast":
        rationale.append("被套期项目是预期交易，未来现金流量尚未确定，适用现金流量套期。")
        cautions.append("需确认该预期交易极可能发生，且套期关系在交易发生前持续有效。")
        return "cash_flow", rationale, cautions
    if kind == "firm_commitment":
        rationale.append("被套期项目是确定承诺，价格变动会影响已确认资产或负债，适用公允价值套期。")
        return "fair_value", rationale, cautions

    if kind in ("asset", "liability"):
        if risk == "interest_rate":
            if "浮动" in desc:
                rationale.append("浮动利率项目未来利息现金流随利率变动，适用现金流量套期。")
                return "cash_flow", rationale, cautions
            rationale.append("固定利率项目的公允价值随利率变动，适用公允价值套期。")
            return "fair_value", rationale, cautions
        if risk == "commodity":
            rationale.append("已确认存货的价格变动直接影响公允价值，适用公允价值套期。")
            return "fair_value", rationale, cautions
        if risk == "fx":
            rationale.append("已确认资产或负债的外币折算随汇率变动，适用公允价值套期。")
            return "fair_value", rationale, cautions
        rationale.append("已确认资产或负债的公允价值变动适用公允价值套期。")
        return "fair_value", rationale, cautions

    rationale.append("按项目性质默认采用现金流量套期，需人工确认。")
    cautions.append("项目性质未识别，请复核被套期项目分类。")
    return "cash_flow", rationale, cautions


def recommend(conn: sqlite3.Connection, exposure_id: str,
              instrument_kind: str | None = None) -> dict:
    exposure = conn.execute("SELECT * FROM exposure WHERE id = ?", (exposure_id,)).fetchone()
    if exposure is None:
        raise KeyError(exposure_id)

    hedge_type, rationale, cautions = _type_for(exposure)
    risk = (exposure["risk"] or "").lower()
    kind = (instrument_kind or "").lower()

    if kind == "option":
        method = "hypothetical_derivative"
        rationale.append("工具含期权，现金流非线性，建议用假设衍生品法。")
    elif risk == "commodity" and kind in ("futures", "forward"):
        method = "regression"
        rationale.append("商品期货与现货存在基差，建议用回归分析并监控 R²。")
    else:
        method = "dollar_offset"
        rationale.append("工具与项目同质、方向相反，可用美元抵销法逐期比较。")

    return {
        "exposureId": exposure_id,
        "hedgeType": hedge_type,
        "hedgeTypeLabel": TYPE_LABELS[hedge_type],
        "method": method,
        "methodLabel": METHOD_LABELS[method],
        "risk": risk,
        "riskLabel": RISK_LABELS.get(risk, risk),
        "rationale": rationale,
        "cautions": cautions,
        "accountingJudgment": "推荐仅供参考，套期类型和比率仍由会计判断并留痕。",
    }
