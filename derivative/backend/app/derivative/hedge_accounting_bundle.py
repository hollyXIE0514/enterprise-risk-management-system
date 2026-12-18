"""Assemble the one-period synthetic futures delivery for hedge accounting."""

from __future__ import annotations

from datetime import date, datetime
import hashlib
import json
import math

from .bundle_output import _check_input_content
from .calculation_checks import check_independent_value
from .gates import load_gate_catalogs
from .pricing_futures import FuturesMark, price_futures_marks
from .schema_validation import load_bundle_schema, validate_schema


CLASSIFICATION = "SYNTHETIC_TEST_ONLY"
METHOD = "SYNTHETIC_FUTURES_ACCOUNTING_V1"


def _fixture_value(fields: dict, key: str) -> float:
    value = fields[key]
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"INVALID_POSITIVE_VALUE:{key}")
    return value


def _required_text(fields: dict, key: str) -> str:
    value = fields[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"MISSING_TEXT:{key}")
    return value


def _verify_case(case: dict, raw: dict, group: dict) -> None:
    if (case.get("kind") != "CaseAnalysisBundle" or
            case.get("classification") != CLASSIFICATION or
            case.get("outcome") != "SUCCESS" or case.get("identity_status") != "CONFIRMED"):
        raise ValueError("CASE_NOT_READY")
    if (case.get("bundle_id") != raw["case_bundle_id"] or
            any(case.get(key) != raw[key] for key in ("task_id", "company_id", "as_of", "generation_id"))):
        raise ValueError("CASE_BUNDLE_MISMATCH")
    paths = [path for path in case["risk_paths"] if path.get("risk_path_id") == group["risk_path_id"]]
    if (len(paths) != 1 or paths[0].get("commodity_id") != group["commodity_id"] or
            paths[0].get("direction_code") != "INPUT_COST" or paths[0].get("exposure_direction") != "UP"):
        raise ValueError("CASE_RISK_PATH_MISMATCH")
    if not isinstance(case.get("reference_ids"), list) or not case["reference_ids"]:
        raise ValueError("CASE_REFERENCES_MISSING")
    path_refs = paths[0].get("reference_ids")
    source_ids = {source["source_record_id"] for source in raw["source_refs"]}
    if (not isinstance(path_refs, list) or not path_refs or
            not set(path_refs) <= set(case["reference_ids"]) <= source_ids):
        raise ValueError("CASE_REFERENCES_UNRESOLVED")


def _measure(terms: dict, measurement: dict, qty: float, multiplier: float,
             expected: dict, trade_start: str, trade_end: str, as_of: str) -> tuple[dict, list]:
    start = datetime.fromisoformat(measurement["designation_as_of"])
    end = datetime.fromisoformat(measurement["market_as_of"])
    if (start.utcoffset() is None or end.utcoffset() is None or start >= end or
            start != datetime.fromisoformat(as_of) or start.date().isoformat() != trade_start or
            end.date() > date.fromisoformat(trade_end) or measurement["currency"] != "CNY"):
        raise ValueError("MEASUREMENT_PERIOD_OR_CURRENCY_MISMATCH")
    tool_start = _fixture_value(measurement, "instrument_price_start")
    tool_end = _fixture_value(measurement, "instrument_price_end")
    item_start = _fixture_value(measurement, "hedged_item_price_start")
    item_end = _fixture_value(measurement, "hedged_item_price_end")
    discount = _fixture_value(measurement, "discount_factor")
    if tool_start != terms["futures_entry_price"]["value"] or item_start != tool_start or item_end != tool_end:
        raise ValueError("MEASUREMENT_PRICE_BASIS_MISMATCH")
    years = (end - start).total_seconds() / (365 * 24 * 60 * 60)
    marks = price_futures_marks([FuturesMark(0, tool_start, 1), FuturesMark(years, tool_end, 1)],
                                "LONG", qty / multiplier, multiplier)
    tool_change = round(marks.variation_present_value, 2)
    item_change = round(-qty * (item_end - item_start) * discount, 2)
    values = {"instrument_fv": tool_change, "hedged_pv": item_change}
    checks = []
    for field, value in values.items():
        check = check_independent_value(value, expected[field], absolute_tolerance=0.005,
                                        relative_tolerance=0)
        if not check.passed:
            raise ValueError(f"INDEPENDENT_VALUE_MISMATCH:{field}")
        checks.append((field, check))
    return {
        **values, "currency": "CNY", "value_kind": "CHANGE_SINCE_DESIGNATION",
        "designation_as_of": measurement["designation_as_of"], "measurement_as_of": measurement["market_as_of"],
        "variation_settlement_cashflow": tool_change, "variation_included_in_instrument_fv": True,
        "post_settlement_tool_balance": 0.0, "discount_factor": discount,
    }, checks


def prepare_hedge_accounting_bundle(raw: dict, projected: dict, case: dict,
                                   fixture: dict, futures_result: dict) -> dict:
    """Return a D-only v2-shaped bundle for the verified synthetic fixture."""
    _check_input_content(projected)
    group, = projected["exposure_inputs"]
    _verify_case(case, raw, group)
    if case != fixture["case_analysis_bundle"]:
        raise ValueError("CASE_CONTENT_MISMATCH")
    if (fixture.get("classification") != CLASSIFICATION or futures_result.get("classification") != CLASSIFICATION or
            futures_result.get("status") != "TEST_ONLY_CALCULATED" or
            any(futures_result[key] != raw[key] for key in ("company_id", "generation_id"))):
        raise ValueError("SYNTHETIC_FUTURES_RESULT_REQUIRED")

    designation, trade, measurement = (fixture[key] for key in ("designation", "trade", "measurement"))
    trade_id = _required_text(trade, "contract_id")
    term_id = _required_text(trade, "term_id")
    (term,) = [item for item in projected["terms_catalog"] if item["term_id"] == term_id]
    (leg,) = [item for item in group["business_legs"] if item["leg_id"] == designation["business_leg_id"]]
    if (tuple(designation[key] for key in ("kind", "hedge_type", "risk")) !=
            ("FORECAST_TRANSACTION", "CASH_FLOW_HEDGE", "COMMODITY") or
            leg["side"] != "PURCHASE" or trade["direction"] != "BUY" or term["venue_type"] != "EXCHANGE" or
            term_id != futures_result["candidate_term_id"] or
            term["fields"]["underlying_index"]["value"]["underlying_kind"] != "FUTURE"):
        raise ValueError("UNSUPPORTED_DESIGNATION_OR_INSTRUMENT")
    term_fields = term["fields"]
    fields = leg["fields"]
    purchase, = fields["quantity_schedule"]["value"]["rows"]
    instrument, = term_fields["notional_schedule"]["value"]["rows"]
    protection, = group["existing_protections"]
    total = _fixture_value(purchase, "quantity")
    locked = fields["fixed_price_portion"]["value"]
    covered = protection["remaining_quantity"]["value"]
    designated = _fixture_value(designation, "quantity")
    multiplier = _fixture_value({"multiplier": term_fields["contract_multiplier"]["value"]}, "multiplier")
    reference = term_fields["mark_schedule"]["value"]["entry_price_ref"]
    start, end = instrument["period_start"], instrument["period_end"]
    delivery_date = fields["delivery_schedule"]["value"]["date"]
    price_formula = fields["price_formula"]["value"]
    underlying = term_fields["underlying_index"]["value"]
    quote, = (quote for quote in projected["market_snapshots"][0]["quotes"] if quote["quote_id"] == reference)
    if (fields["currency"]["value"] != "CNY" or price_formula["result_currency"] != "CNY" or
            underlying["currency"] != "CNY" or term_fields["settlement_rule"]["value"]["currency"] != "CNY" or
            any(unit != "CNY/tonne" for unit in (price_formula["result_unit"], underlying["quote_unit"],
                                                 quote["fields"]["price_or_volatility"]["unit"])) or
            delivery_date != end or underlying["commodity_id"] != group["commodity_id"] or
            price_formula["expression"].get("op") != "MARKET_REF" or
            price_formula["expression"].get("ref_id") != reference):
        raise ValueError("HEDGED_ITEM_BASIS_MISMATCH")
    if (any(type(value) not in (float, int) or not math.isfinite(value) or value < 0 for value in (locked, covered)) or
            not 0 < designated <= total - locked - covered or
            designated != instrument["quantity"] or designated != futures_result["residual_tonnes"] or
            not (designated / multiplier).is_integer() or
            not all(row["unit"] == "tonne" and row["period_start"] == start and row["period_end"] == end
                    for row in (purchase, instrument)) or protection["remaining_quantity"]["unit"] != "tonne" or
            protection["covered_leg_ids"] != [leg["leg_id"]] or protection["position_side"] != "LONG" or
            protection["coverage_rule"]["value"]["underlying_ref"] not in term["underlying_refs"]):
        raise ValueError("DESIGNATED_QUANTITY_OR_COVERAGE_MISMATCH")
    quantities = {"quantity": total, "locked_quantity": locked, "open_quantity": total - locked,
                  "hedge_existing": covered, "unreconciled_quantity": 0,
                  "available_for_designation": total - locked - covered, "designated_quantity": designated,
                  "quantity_unit": "tonne"}

    values, checks = _measure(term_fields, measurement, designated, multiplier, fixture["expected"], start, end, raw["as_of"])
    case_content = {key: value for key, value in case.items() if key != "input_hash"}
    case_hash = hashlib.sha256(json.dumps(case_content, sort_keys=True, ensure_ascii=False,
                                        separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
    catalogs = load_gate_catalogs()
    identity_parts = (METHOD, raw["input_hash"], fixture["input_hash"], case_hash,
                      catalogs.model_version, catalogs.route_version, catalogs.contract_version)
    identity = hashlib.sha256(":".join(identity_parts).encode("utf-8")).hexdigest()
    exposure_id = f"DERIVED_{group['exposure_input_id']}"
    proposal_id, model_run_id = f"PROPOSAL_{identity}", f"MODEL_{identity}"
    source = _required_text(measurement, "source_ref")
    item = {key: _required_text(designation, key) for key in ("item_id", "kind", "account", "hedge_type", "risk")}
    item.update({"maturity": delivery_date, "business_leg_id": leg["leg_id"],
                 "quantity": designated, "reference_ids": [leg["leg_id"], reference]})
    contract = {"contract_id": trade_id, "term_id": term_id, "term_version": term["term_version"],
                "instrument_kind": "FUTURE", "notional": round(designated * measurement["instrument_price_start"], 2),
                "currency": values["currency"], "start": start, "end": end, "price": measurement["instrument_price_start"],
                "direction": trade["direction"], "multiplier": multiplier, "lots": int(designated / multiplier),
                "counterparty": _required_text(trade, "counterparty"),
                "credit_rating": _required_text(trade, "credit_rating"), "reference_ids": [term_id, source]}
    field_values = {**group["fields"], "price_basis": fields["basis_adjustment"],
                    "net_price_sensitive_quantity": {**fields["quantity_schedule"],
                        "value": futures_result["residual_tonnes"], "value_type": "NUMBER",
                        "verification_method": "DERIVATIVE_AFFINE_SENSITIVITY_V1", "verification_status": "CHECKED"}}
    model_proposal = {"term_ids": [term_id], "pricing_model_id": "SYNTHETIC_FUTURES_MARKS",
                      "numerical_method_id": "DETERMINISTIC_MARK_DIFFERENCE", "applicability_rule_id": METHOD,
                      "assumptions": [source], "rationale": "One equal-basis synthetic long futures hedge",
                      "catalog_version": catalogs.model_version, "rules_version": catalogs.route_version}
    records = [{"validation_record_id": f"{model_run_id}_{field}", "check_id": f"{check.check_id}_{field}",
                "status": "PASS", "target_id": model_run_id, "method_version": METHOD,
                "reason": check.detail, "absolute_error": check.observed, "tolerance": check.limit}
               for field, check in checks]

    output = {key: raw[key] for key in ("task_id", "company_id", "as_of", "generation_id", "input_version",
                                      "input_hash", "case_bundle_id")}
    output.update({
        "kind": "DerivativesBundle", "schema_version": "2.0", "bundle_id": f"HEDGE_ACCOUNTING_{identity}",
        "input_bundle_id": raw["bundle_id"], "producer_node": "DERIVATIVE", "classification": CLASSIFICATION,
        "delivery_scope": "HEDGE_ACCOUNTING_INTEGRATION", "status": "SUCCESS",
        "case_content_sha256": case_hash,
        "reference_ids": sorted(set(raw["reference_ids"] + case["reference_ids"] + [source, leg["leg_id"]])),
        "applicability_rules_version": catalogs.route_version, "contract_rules_version": catalogs.contract_version,
        "hedged_item": item, "contract_terms": contract,
        "hedge_accounting": {"contract_version": "1.0", "case_fixture_hash": fixture["input_hash"],
                             "model_run_id": model_run_id, "proposal_id": proposal_id, "exposure_id": exposure_id,
                             "measurement_snapshot": measurement},
        "exposure_assessments": [{"assessment_id": f"ASSESSMENT_{exposure_id}", "status": "DETERMINED",
                                  "exposure_input_id": group["exposure_input_id"], "risk_path_id": group["risk_path_id"],
                                  "exposure_ids": [exposure_id], "reason": "Synthetic purchase quantities reconciled",
                                  "data_gap_paths": []}],
        "exposures": [{**quantities, "exposure_id": exposure_id, "exposure_input_ids": [group["exposure_input_id"]],
                       "commodity_id": group["commodity_id"], "risk_path_id": group["risk_path_id"],
                       "adverse_price_direction": "UP", "business_legs": group["business_legs"],
                       "existing_protections": group["existing_protections"], "fields": field_values,
                       "exposure_source_status": "USER_PROVIDED_UNCORROBORATED", "hedged_item": item,
                       "hedge_coverage_basis": {"business_leg_id": leg["leg_id"], "start": start, "end": end,
                                                "price_reference_id": reference, "existing_term_id": protection["term_id"]}}],
        "proposals": [{"proposal_id": proposal_id, "exposure_id": exposure_id, "product_code": term["product_code"],
                       "product_type": "FUTURE", "term_ids": [term_id], "strategy_term_id": None,
                       "branch_status": "QUANTIFIED", "suitability_reason": "Fixed synthetic integration case",
                       "model_proposals": [model_proposal], "rejection_reasons": [],
                       "model_run_id": model_run_id, "contract_id": trade_id}],
        "model_runs": [{"model_run_id": model_run_id, "input_hash": raw["input_hash"], "term_ids": [term_id],
                        "term_version_refs": [term["term_version"]], "market_as_of": measurement["market_as_of"],
                        "market_snapshot_id": _required_text(measurement, "market_snapshot_id"),
                        "model_proposal": model_proposal, "applicability_status": "CHECKED", "validation_status": "CHECKED",
                        "engine_version": METHOD, "code_version": METHOD, "dependency_versions": {}, "random_seed": None,
                        "validation_records": [record["validation_record_id"] for record in records], "results": values,
                        "limitations": ["Synthetic accounting integration only; instrument_fv includes variation settlement."]}],
        "validation_records": records, "contract_drafts": [], "recommendations": [],
        "analysis_results": [], "supplement_requests": [], "data_gaps": [],
    })
    schema = validate_schema(output, load_bundle_schema())
    if not schema.accepted:
        raise ValueError(f"OUTPUT_SCHEMA_REJECTED:{schema.issues[:3]}")
    return output
