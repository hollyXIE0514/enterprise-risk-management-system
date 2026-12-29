"""有效性定量方法：自动建议、可用性与指标计算。

准则要求证明经济关系、信用风险不占主导及套期比率合理，但不强制某一统计公式。
本模块的 6 期/80%/R² 等阈值只作为系统内控辅助，不替代会计判断。
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from .designation import METHOD_LABELS

MIN_REGRESSION_OBSERVATIONS = 6
REGRESSION_R2_FLOOR = Decimal("0.8000")
REGRESSION_SLOPE_RANGE = (Decimal("0.80"), Decimal("1.25"))

METHOD_OPTIONS = [
    {"code": "dollar_offset", "label": METHOD_LABELS["dollar_offset"],
     "description": "比较本期工具变动与被套期项目变动的绝对额，较小值 ÷ 较大值。"},
    {"code": "regression", "label": METHOD_LABELS["regression"],
     "description": f"用多个估值日的配对变动拟合斜率与 R²；至少需要 {MIN_REGRESSION_OBSERVATIONS} 个不同估值日。"},
    {"code": "hypothetical_derivative", "label": METHOD_LABELS["hypothetical_derivative"],
     "description": "以与被套期项目条款匹配的假设衍生品变动为基准，与真实工具变动比较；适用于期权等非线性工具。"},
]
_VALID = {item["code"] for item in METHOD_OPTIONS}


def _code(value) -> str:
    text = str(value or "").strip()
    return text if text in _VALID else ""


def is_valid(code: str) -> bool:
    return str(code or "").strip() in _VALID


def label(code: str) -> str:
    return METHOD_LABELS.get(code, code)


def recommend(instrument_kind: str, risk: str, sample_count: int) -> dict:
    """根据工具类型、风险和可用估值期数给出建议；仅建议，需人工确认。"""
    sample_count = int(sample_count or 0)
    if instrument_kind == "option":
        return {"method": "hypothetical_derivative", "label": METHOD_LABELS["hypothetical_derivative"],
                "reason": "期权具有非线性，使用假设衍生品法把工具的即期/内在价值与被套期项目的风险变动比较。"}
    if risk == "commodity" and instrument_kind in ("futures", "forward"):
        if sample_count >= MIN_REGRESSION_OBSERVATIONS:
            return {"method": "regression", "label": METHOD_LABELS["regression"],
                    "reason": f"商品期货/远期与现货存在基差，当前有 {sample_count} 个估值日，可用回归分析观察斜率和 R²。"}
        return {"method": "dollar_offset", "label": METHOD_LABELS["dollar_offset"],
                "reason": (f"商品期货/远期理论上宜用回归分析，但当前只有 {sample_count} 个不同估值日，"
                           f"少于最低 {MIN_REGRESSION_OBSERVATIONS} 期，暂用美元抵销法；建议补充历史估值。")}
    return {"method": "dollar_offset", "label": METHOD_LABELS["dollar_offset"],
            "reason": "工具与被套期项目的条款较匹配，可用美元抵销法逐期比较。"}


def options(sample_count: int) -> list[dict]:
    prepared = []
    for item in METHOD_OPTIONS:
        row = dict(item)
        if item["code"] == "regression":
            row["available"] = int(sample_count or 0) >= MIN_REGRESSION_OBSERVATIONS
        else:
            row["available"] = True
        prepared.append(row)
    return prepared


def _d(value) -> Decimal:
    return Decimal(str(value))


def _compact(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.0001")))


def _dollar_offset(instrument_fv, hedged_pv) -> Decimal:
    a, b = abs(_d(instrument_fv)), abs(_d(hedged_pv))
    if not a or not b:
        return Decimal("0.0000")
    return (min(a, b) / max(a, b)).quantize(Decimal("0.0001"))


def metrics(method: str, instrument_fv, hedged_pv, observations: list[dict] | None = None) -> dict:
    """返回当前方法的展示指标；不直接改变准则三条件的判断。"""
    method = _code(method) or "dollar_offset"
    observations = observations or []
    result = {
        "method": method, "label": label(method), "available": True,
        "offset": float(_dollar_offset(instrument_fv, hedged_pv)),
        "r2": None, "slope": None, "sampleSize": len(observations),
        "notes": [],
    }
    if method == "hypothetical_derivative":
        result["hypotheticalChange"] = float(-_d(hedged_pv))
        result["notes"].append("以被套期项目未来现金流量现值变动作为同条款假设衍生品的变动基准。")
    if method == "dollar_offset":
        return result
    if method != "regression":
        return result

    if len(observations) < MIN_REGRESSION_OBSERVATIONS:
        result["available"] = False
        result["notes"].append(f"回归分析至少需要 {MIN_REGRESSION_OBSERVATIONS} 个不同估值日，当前 {len(observations)} 期。")
        return result
    try:
        xs = [_d(o["hedged_pv"]) for o in observations]
        ys = [_d(o["instrument_fv"]) for o in observations]
    except (KeyError, InvalidOperation, TypeError, ValueError):
        result["available"] = False
        result["notes"].append("估值序列格式不完整，无法计算回归。")
        return result
    n = Decimal(len(xs))
    mean_x, mean_y = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mean_x) ** 2 for x in xs)
    syy = sum((y - mean_y) ** 2 for y in ys)
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    if sxx == 0 or syy == 0:
        result["available"] = False
        result["notes"].append("估值变动序列没有波动，无法计算回归。")
        return result
    slope = sxy / sxx
    r2 = (sxy * sxy) / (sxx * syy)
    result["slope"] = _compact(slope)
    result["r2"] = _compact(r2)
    result["notes"].append(
        f"回归分析：斜率 {slope.quantize(Decimal('0.0001'))}，R² {r2.quantize(Decimal('0.0001'))}，样本 {len(xs)} 期。"
    )
    if abs(slope) < REGRESSION_SLOPE_RANGE[0] or abs(slope) > REGRESSION_SLOPE_RANGE[1] or r2 < REGRESSION_R2_FLOOR:
        result["notes"].append("回归结果未同时达到系统内控参考：|斜率| 0.80–1.25 且 R² ≥ 0.80；请人工复核。")
    return result
