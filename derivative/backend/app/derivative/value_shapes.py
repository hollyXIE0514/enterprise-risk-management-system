"""Bounded structural checks for RiskCase OBJECT values.

This does not interpret contract prose, fetch sources or certify a payoff.
Unknown operations and untyped high-risk fields fail closed. Product-specific
semantic and unit checks must follow after the real clause mapping is agreed.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from .gates import GateDecision, GateIssue


_OPS = frozenset({
    "CONSTANT", "FIELD_REF", "FIXING_REF", "MARKET_REF", "ADD", "SUBTRACT",
    "MULTIPLY", "DIVIDE", "MIN", "MAX", "POSITIVE_PART", "COMPARE", "IF",
    "WEIGHTED_AVERAGE", "GEOMETRIC_AVERAGE", "RUNNING_EXTREMUM", "CUMULATIVE",
})
SUPPORTED_OBJECT_FIELDS = frozenset({
    "price_formula", "payoff_definition", "quantity_schedule",
    "notional_schedule", "underlying_index", "exercise_rule",
    "observation_schedule", "monitoring_schedule", "quote_convention",
})
_REFERENCES = frozenset({"FIELD_REF", "FIXING_REF", "MARKET_REF"})
_BINARY = frozenset({"SUBTRACT", "DIVIDE", "COMPARE"})
_MULTI = frozenset({"ADD", "MULTIPLY", "MIN", "MAX", "WEIGHTED_AVERAGE",
                    "GEOMETRIC_AVERAGE", "CUMULATIVE"})


def _id(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _finite(value: object) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


def _issue(path: str) -> GateIssue:
    return GateIssue("OBJECT_SHAPE_INVALID", path)


def _expression(node: object, path: str, depth: int,
                issues: list[GateIssue]) -> None:
    if depth > 32 or not isinstance(node, Mapping):
        issues.append(_issue(path))
        return
    op = node.get("op")
    if not isinstance(op, str) or op not in _OPS or not _id(node.get("unit")) or "currency" not in node:
        issues.append(_issue(path))
        return
    if node["currency"] is not None and not _id(node["currency"]):
        issues.append(_issue(path + ".currency"))
    if op == "CONSTANT":
        if not _finite(node.get("value")):
            issues.append(_issue(path + ".value"))
        return
    if op in _REFERENCES:
        if not _id(node.get("ref_id")):
            issues.append(_issue(path + ".ref_id"))
        return
    args = node.get("args")
    if not isinstance(args, list):
        issues.append(_issue(path + ".args"))
        return
    count = 2 if op in _BINARY else 3 if op == "IF" else 1 if op in (
        "POSITIVE_PART", "RUNNING_EXTREMUM") else None
    if (count is not None and len(args) != count or
            op in _MULTI and len(args) < 1):
        issues.append(_issue(path + ".args"))
    if op == "COMPARE" and node.get("comparison") not in ("LT", "LE", "EQ", "GE", "GT"):
        issues.append(_issue(path + ".comparison"))
    if op == "RUNNING_EXTREMUM" and node.get("extremum") not in ("MIN", "MAX"):
        issues.append(_issue(path + ".extremum"))
    if op == "WEIGHTED_AVERAGE":
        weights = node.get("weights")
        if (not isinstance(weights, list) or len(weights) != len(args) or
                any(not _finite(weight) or weight < 0 for weight in weights) or
                not any(weight > 0 for weight in weights)):
            issues.append(_issue(path + ".weights"))
    for index, arg in enumerate(args):
        _expression(arg, f"{path}.args.{index}", depth + 1, issues)


def _required(value: Mapping, names: tuple[str, ...], path: str,
              issues: list[GateIssue]) -> None:
    for name in names:
        if name not in value:
            issues.append(_issue(path + "." + name))


def check_object_value(field_name: str, value: object) -> GateDecision:
    """Check a supported internal shape without accepting product semantics."""
    if not _id(field_name) or not isinstance(value, Mapping):
        return GateDecision((_issue(str(field_name)),))
    issues: list[GateIssue] = []
    if field_name in ("price_formula", "payoff_definition"):
        _required(value, ("expression_kind", "expression", "result_unit",
                          "result_currency", "rounding_rule"), field_name, issues)
        if not all(_id(value.get(key)) for key in (
                "expression_kind", "result_unit", "rounding_rule")):
            issues.append(_issue(field_name))
        if ("result_currency" in value and value["result_currency"] is not None and
                not _id(value["result_currency"])):
            issues.append(_issue(field_name + ".result_currency"))
        _expression(value.get("expression"), field_name + ".expression", 0, issues)
    elif field_name in ("quantity_schedule", "notional_schedule"):
        _required(value, ("schedule_kind", "rows"), field_name, issues)
        rows = value.get("rows")
        if not _id(value.get("schedule_kind")) or not isinstance(rows, list) or not rows:
            issues.append(_issue(field_name + ".rows"))
        else:
            for index, row in enumerate(rows):
                path = f"{field_name}.rows.{index}"
                if not isinstance(row, Mapping):
                    issues.append(_issue(path))
                    continue
                _required(row, ("period_start", "period_end", "quantity",
                                "unit", "status"), path, issues)
                if (not all(_id(row.get(key)) for key in (
                        "period_start", "period_end", "unit", "status")) or
                        row.get("quantity") is not None and not _finite(row["quantity"])):
                    issues.append(_issue(path))
                if row.get("quantity") is None:
                    lower, upper = row.get("minimum"), row.get("maximum")
                    if (not _finite(lower) or not _finite(upper) or
                            lower < 0 or upper < lower):
                        issues.append(_issue(path + ".minimum/maximum"))
    elif field_name == "underlying_index":
        _required(value, ("underlying_kind", "commodity_id", "source_code",
                          "delivery_period", "quote_unit", "currency",
                          "timezone"), field_name, issues)
        if value.get("underlying_kind") not in ("SPOT", "INDEX", "FUTURE", "FORWARD"):
            issues.append(_issue(field_name + ".underlying_kind"))
        if not all(_id(value.get(key)) for key in (
                "commodity_id", "source_code", "quote_unit", "currency", "timezone")):
            issues.append(_issue(field_name))
    elif field_name == "exercise_rule":
        _required(value, ("style", "deadline", "exercise_quantity_rule",
                          "resulting_position_ref"), field_name, issues)
        if value.get("style") not in ("EUROPEAN", "AMERICAN", "BERMUDAN"):
            issues.append(_issue(field_name + ".style"))
        if not (isinstance(value.get("exercise_times"), list) and value["exercise_times"]) and not _id(
                value.get("date_rule")):
            issues.append(_issue(field_name + ".exercise_times/date_rule"))
    elif field_name in ("observation_schedule", "monitoring_schedule"):
        _required(value, ("monitoring_kind", "price_source_ref",
                          "boundary_equality_rule"), field_name, issues)
        if value.get("monitoring_kind") not in ("DISCRETE", "CONTINUOUS"):
            issues.append(_issue(field_name + ".monitoring_kind"))
        if not (isinstance(value.get("times"), list) and value["times"]) and not _id(
                value.get("date_rule")):
            issues.append(_issue(field_name + ".times/date_rule"))
    elif field_name == "quote_convention":
        _required(value, ("instrument_ref", "quote_basis", "price_or_vol_kind",
                          "volatility_model", "tenor_or_expiry", "strike",
                          "delivery_period", "bid_ask_side"), field_name, issues)
        kind = value.get("price_or_vol_kind")
        if kind not in ("PRICE", "VOLATILITY"):
            issues.append(_issue(field_name + ".price_or_vol_kind"))
        if kind == "VOLATILITY" and value.get("volatility_model") not in (
                "NORMAL", "LOGNORMAL"):
            issues.append(_issue(field_name + ".volatility_model"))
        if not _id(value.get("instrument_ref")) or not _id(value.get("quote_basis")):
            issues.append(_issue(field_name))
    else:
        return GateDecision((GateIssue("OBJECT_SHAPE_UNDEFINED", field_name),))
    return GateDecision(tuple(issues))
