"""Fail-closed affine price exposure from RiskCase's original business legs.

This module only determines a price sensitivity for explicitly linear,
single-commodity claims. It does not infer missing business facts or certify
the complete enterprise exposure model.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from .input_acceptance import accept_input_bundle


@dataclass(frozen=True)
class AffineExposure:
    status: str
    purchase_sensitivity: float | None
    sale_sensitivity: float | None
    existing_hedge_sensitivity: float | None
    residual_purchase_sensitivity: float | None
    unit: str | None
    issues: tuple[str, ...]


def _number(value: object) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("finite numeric claim required")
    return float(value)


def _claim(fields: Mapping, name: str):
    item = fields.get(name)
    if not isinstance(item, Mapping) or item.get("field_status") in (
            "UNKNOWN", "NOT_APPLICABLE") or item.get("value") is None:
        raise LookupError(name)
    return item["value"]


def _affine_typed(node: Mapping, reference_id: str,
                  reference_values: Mapping[str, float]) -> tuple[float, float, str, str | None]:
    if not isinstance(node, Mapping):
        raise ValueError("price expression must be typed")
    unit, currency = node.get("unit"), node.get("currency")
    if not isinstance(unit, str) or not unit or (
            currency is not None and not isinstance(currency, str)):
        raise ValueError("price expression unit or currency missing")
    op = node.get("op")
    if op == "CONSTANT":
        return _number(node.get("value")), 0.0, unit, currency
    if op == "MARKET_REF":
        if node.get("ref_id") == reference_id:
            return 0.0, 1.0, unit, currency
        if node.get("ref_id") not in reference_values:
            raise ValueError("unmapped price reference")
        return _number(reference_values[node["ref_id"]]), 0.0, unit, currency
    args = node.get("args")
    if not isinstance(args, list) or len(args) < 2:
        raise ValueError("unsupported price expression")
    parts = [_affine_typed(arg, reference_id, reference_values) for arg in args]
    if op == "ADD":
        if any((part[2], part[3]) != (unit, currency) for part in parts):
            raise ValueError("price addition unit mismatch")
        return (math.fsum(x[0] for x in parts),
                math.fsum(x[1] for x in parts), unit, currency)
    if op == "SUBTRACT" and len(parts) == 2:
        if any((part[2], part[3]) != (unit, currency) for part in parts):
            raise ValueError("price subtraction unit mismatch")
        return (parts[0][0] - parts[1][0],
                parts[0][1] - parts[1][1], unit, currency)
    if op == "MULTIPLY" and len(parts) == 2:
        a, b = parts
        if (a[2], a[3]) == ("fraction", None):
            priced = b
        elif (b[2], b[3]) == ("fraction", None):
            priced = a
        else:
            raise ValueError("price multiplication needs dimensionless factor")
        if (priced[2], priced[3]) != (unit, currency):
            raise ValueError("price multiplication result unit mismatch")
        if a[1] != 0 and b[1] != 0:
            raise ValueError("nonlinear price formula")
        return (a[0] * b[0], a[0] * b[1] + a[1] * b[0],
                unit, currency)
    raise ValueError("unsupported or nonlinear price formula")


def _affine(node: Mapping, reference_id: str,
            reference_values: Mapping[str, float], *,
            expected_unit: str | None = None,
            expected_currency: str | None = None) -> tuple[float, float]:
    intercept, slope, unit, currency = _affine_typed(
        node, reference_id, reference_values)
    if expected_unit is not None and unit != expected_unit:
        raise ValueError("price formula result unit mismatch")
    if expected_currency is not None and currency != expected_currency:
        raise ValueError("price formula result currency mismatch")
    if not math.isfinite(intercept) or not math.isfinite(slope):
        raise ValueError("price formula overflows finite range")
    return intercept, slope


def _stopped(status: str, issue: str) -> AffineExposure:
    return AffineExposure(status, None, None, None, None, None, (issue,))


def assess_affine_exposure(
    bundle: Mapping, *, reference_id: str, underlying_ref: str,
    expected_generation_id: str | None = None,
) -> AffineExposure:
    """Assess one exposure group when all constituent prices are affine."""
    if expected_generation_id is not None and bundle.get(
            "generation_id") != expected_generation_id:
        return _stopped("INPUT_REJECTED", "GENERATION_MISMATCH")
    decision = accept_input_bundle(bundle)
    if not decision.accepted:
        return _stopped("INPUT_REJECTED", decision.codes[0])
    try:
        groups = bundle["exposure_inputs"]
        if len(groups) != 1:
            raise ValueError("one exposure group required")
        group = groups[0]
        reference_values = {
            quote["quote_id"]: quote["fields"]["price_or_volatility"]["value"]
            for snapshot in bundle["market_snapshots"]
            for quote in snapshot["quotes"]
        }
        purchase = sale = 0.0
        units = set()
        for leg in group["business_legs"]:
            fields = leg["fields"]
            schedule = _claim(fields, "quantity_schedule")
            rows = schedule["rows"]
            if len(rows) != 1:
                raise ValueError("one-period business leg required")
            quantity = _number(rows[0]["quantity"])
            fixed = _number(_claim(fields, "fixed_price_portion"))
            if quantity < 0 or fixed < 0 or fixed > quantity:
                raise ValueError("invalid fixed quantity")
            units.add(rows[0]["unit"])
            formula = _claim(fields, "price_formula")
            _, slope = _affine(
                formula["expression"], reference_id, reference_values,
                expected_unit=formula["result_unit"],
                expected_currency=formula["result_currency"])
            sensitivity = (quantity - fixed) * slope
            if leg["side"] == "PURCHASE":
                purchase += sensitivity
            elif leg["side"] == "SALE":
                sale += sensitivity
            else:
                raise ValueError("unknown business side")
        hedge = 0.0
        term_by_id = {item["term_id"]: item for item in bundle["terms_catalog"]}
        for protection in group["existing_protections"]:
            term = term_by_id.get(protection["term_id"])
            if term is None or term["product_code"] != "COMMODITY_LINEAR":
                raise ValueError("existing protection term missing or unsupported")
            remaining = _number(_claim(protection, "remaining_quantity"))
            if remaining < 0:
                raise ValueError("negative protection quantity")
            units.add(protection["remaining_quantity"]["unit"])
            rule = _claim(protection, "coverage_rule")
            if rule.get("underlying_ref") != underlying_ref:
                raise ValueError("protection underlying mismatch")
            delta = _number(rule.get("price_delta_per_tonne"))
            hedge += (1 if protection["position_side"] == "LONG" else -1) * remaining * delta
        if units != {"tonne"}:
            raise ValueError("quantity unit mismatch")
        residual = purchase - sale - hedge
        if not all(math.isfinite(x) for x in (purchase, sale, hedge, residual)):
            raise ValueError("sensitivity overflow")
        return AffineExposure("DETERMINED", purchase, sale, hedge, residual,
                              "tonne", ())
    except LookupError as error:
        return _stopped("INPUT_GAP", f"FIELD_UNKNOWN:{error.args[0]}")
    except (KeyError, TypeError, ValueError, IndexError) as error:
        return _stopped("INPUT_REJECTED", str(error))
