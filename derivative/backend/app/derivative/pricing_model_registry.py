"""Audit the multi-batch simulator's pricing routes before ranking.

This inventory cannot enable enterprise model selection or certify a price.
Reference methods describe checks available to implement, not completed checks.
"""
from datetime import date
from math import isfinite

from .simulation_multibatch_contract import pricing_inputs


VERSION = "SIMULATION_PRICING_ROUTES_V2"

# venue, exercise, primary algorithm, independent numerical method
_AMERICAN = ("EXCHANGE", "AMERICAN", "AMERICAN_FUTURES_TREE_300_STEPS", "FUTURES_FINITE_DIFFERENCE")
_PATH = ("OTC", "EUROPEAN", "CONDITIONAL_PATH_MONTE_CARLO", "FULL_PATH_MONTE_CARLO")
_ROUTES = {
    "FUTURE": ("EXCHANGE", None, "LINEAR_FUTURE", "CASHFLOW_RECONCILIATION"),
    "AMERICAN_CALL": _AMERICAN,
    "AMERICAN_PUT": _AMERICAN,
    "LISTED_COLLAR": _AMERICAN,
    "OTC_COLLAR": ("OTC", "EUROPEAN", "BLACK76", "LOGNORMAL_QUADRATURE"),
    "OTC_ASIAN_CALL": _PATH,
    "OTC_ASIAN_PUT": _PATH,
    "OTC_BARRIER_CALL": _PATH,
    "OTC_BARRIER_PUT": _PATH,
}


def _positive(value):
    return type(value) in (float, int) and isfinite(value) and value > 0


def _check_terms(quote, contract, as_of):
    product = quote.get("product")
    if product not in _ROUTES:
        raise ValueError("未登记的仿真产品")
    venue, exercise, primary, reference = _ROUTES[product]
    direction = quote.get("direction")
    if (type(direction) is not int or direction not in (-1, 1)
            or quote.get("venue") != venue or quote.get("exercise_style") != exercise
            or quote.get("contract_month") != contract["contract_month"]
            or quote.get("expiry") != contract["hedge_end"]
            or date.fromisoformat(contract["hedge_end"]) <= as_of):
        raise ValueError("仿真合约方向、场所、行权方式或期限不符")

    collar = product in ("LISTED_COLLAR", "OTC_COLLAR")
    path = product.startswith(("OTC_ASIAN_", "OTC_BARRIER_"))
    barrier = product.startswith("OTC_BARRIER_")
    features = ((collar, {"sold_right", "sold_strike"}), (path, {"observation_dates"}),
                (barrier, {"barrier_type", "barrier_cny_per_tonne", "touch_rule"}))
    for required, fields in features:
        if (required and not fields <= quote.keys()) or (not required and fields & quote.keys()):
            raise ValueError("仿真产品与附加条款不匹配")

    if product == "FUTURE":
        if (quote.get("entry_cny_per_tonne") != contract["forward"]
                or "right" in quote or "strike_cny_per_tonne" in quote):
            raise ValueError("期货建仓价或条款不符")
        return dict(model_id="LINEAR_FUTURE", method_id=primary, reference_method_id=reference,
                    comparison_status="NOT_APPLICABLE", excluded_models={})

    right, opposite = ("CALL", "PUT") if direction == 1 else ("PUT", "CALL")
    if (quote.get("right") != right or (not collar and not product.endswith("_" + right))
            or not _positive(quote.get("strike_cny_per_tonne"))):
        raise ValueError("期权方向或行权价不符")
    if collar and (quote["sold_right"] != opposite or not _positive(quote["sold_strike"])
                   or direction * (quote["strike_cny_per_tonne"] - quote["sold_strike"]) < 0):
        raise ValueError("领口卖出腿方向或行权价不符")
    if path:
        days = quote["observation_dates"]
        if (not days or days != contract["observations"] or days[-1] != quote["expiry"]
                or list(days) != sorted(set(days)) or date.fromisoformat(days[0]) <= as_of):
            raise ValueError("路径期权观察日期不符")
    if barrier and (quote["barrier_type"] != ("UP_IN" if direction == 1 else "DOWN_IN")
                    or quote["touch_rule"] != "AT_OR_BEYOND"
                    or not _positive(quote["barrier_cny_per_tonne"])):
        raise ValueError("障碍类型、触碰规则或障碍价不符")

    return dict(model_id="LOGNORMAL_FUTURES", method_id=primary, reference_method_id=reference,
                comparison_status="NOT_RUN", comparison_model_id="BACHELIER", excluded_models={})


def pricing_routes(case, series, quotes, input_hash):
    """Register the existing synthetic marks without changing offers or their hashes."""
    if case.get("classification") != "SYNTHETIC_TEST_ONLY" or case.get("currency") != "CNY":
        raise ValueError("仿真定价路线只适用于 CNY 的 SYNTHETIC_TEST_ONLY 输入")
    as_of = date.fromisoformat(case["as_of"])
    routes = {}
    for key, quote in quotes.items():
        contract = series.get(quote.get("series"))
        if (not contract or not _positive(contract.get("forward")) or key != quote.get("quote_id")
                or key != f"{quote.get('series')}:{quote.get('product')}:{quote.get('direction')}"):
            raise ValueError("报价编号、合约或期价不符")
        route = _check_terms(quote, contract, as_of)
        if quote["product"] != "FUTURE":
            factors = pricing_inputs(case["quotes"], contract["forward"], case["as_of"], quote["expiry"])
            if (not all(type(v) in (int, float) and isfinite(v) for v in factors.values())
                    or factors["volatility"] < 0):
                raise ValueError("仿真定价参数无效")
        routes[key] = route
    return {"version": VERSION, "classification": case["classification"], "input_hash": input_hash,
            "by_quote": routes}
