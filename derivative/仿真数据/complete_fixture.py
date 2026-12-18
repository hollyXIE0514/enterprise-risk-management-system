"""Complete test-only inputs for one single-commodity vanilla option path.

No real entity, exchange, observation, or legal term is represented here.
The canonical fixture stays outside the production v2 field-status enum.
"""

from __future__ import annotations

import copy
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.derivative.input_acceptance import accept_input_bundle

from simulate import (
    AS_OF, OBSERVED, PERMISSION_ID, SOURCE_ID, _digest, _field,
    _not_applicable, _quote, build_fixture, validation_projection,
)

HERE = Path(__file__).resolve().parent
HISTORY_DATES = ("2029-12-03", "2029-12-10", "2029-12-17",
                 "2029-12-24", "2029-12-31")


def _history(series_id: str, values: tuple[float, ...],
             unit: str, instrument: str) -> dict:
    observations = []
    for index, (day, value) in enumerate(zip(HISTORY_DATES, values, strict=True)):
        observed = f"{day}T16:00:00+08:00"
        available = (datetime.fromisoformat(observed) +
                     timedelta(hours=1)).isoformat()
        claim = _field(value, "NUMBER", unit,
                       "CNY" if unit == "CNY/tonne" else None)
        claim["observed_at"] = observed
        observations.append({
            "observation_id": f"{series_id}_{index + 1}",
            "commodity_or_contract_ref": instrument,
            "observed_at": observed, "available_at": available,
            "revision_status": "ORIGINAL", "value": claim,
        })
    return {
        "history_set_id": series_id, "series_type": series_id,
        "observations": observations,
        "source_ref": SOURCE_ID, "permission_ref": PERMISSION_ID,
    }


def _stress(name: str, value: float, unit: str) -> dict:
    return {
        "risk_factor": _field(name, "STRING"),
        "scenario_kind": _field("SYNTHETIC_STRESS", "STRING"),
        "boundary_or_event": _field(value, "NUMBER", unit,
                                    "CNY" if unit == "CNY/tonne" else None),
        "applicable_period": _field("2030-07", "STRING"),
        "joint_move_rule": _field({
            "group_id": "SYN_JOINT_STRESS_001",
            "time_alignment": "SAME_SCENARIO_DATE",
            "frozen_before_selection": True,
        }, "OBJECT"),
    }


def _set_bid_ask(quote: dict, side: str, lots: int) -> dict:
    quote["quote_kind"] = f"EXECUTABLE_{side}"
    quote["fields"]["bid_ask_side"]["value"] = side
    quote["fields"]["quoted_quantity"]["value"] = lots
    quote["fields"]["quote_convention"]["value"]["bid_ask_side"] = side
    quote["fields"]["market_state"]["value"] = "SYNTHETIC_OPEN"
    return quote


def build_complete_fixture() -> dict:
    """Build a fresh A/B/C fixture with no unknown selected-path fields."""
    fixture = build_fixture()
    manifest = fixture["manifest"]
    manifest.update({
        "generator_version": "2", "scenario_id": "SYN_COMPLETE_LONG_CALL",
        "scope": "one_single_commodity_vanilla_option_input_path",
        "rounds": ["A_business", "B_market_history", "C_terms_context"],
    })
    bundle = fixture["input_bundle"]
    bundle["bundle_id"] = "SYN_COMPLETE_INPUT_001"
    bundle["generation_id"] = "SYN_COMPLETE_GENERATION_001"
    bundle["case_bundle_id"] = "SYN_COMPLETE_CASE_001"
    fixture["risk_case_context"]["case_bundle_id"] = bundle["case_bundle_id"]

    # A: original business evidence and enterprise constraints.
    fixture["risk_case_bundle"] = {
        "kind": "CaseAnalysisBundle", "schema_version": "TEST_CONTEXT_1",
        "bundle_id": bundle["case_bundle_id"], "task_id": bundle["task_id"],
        "company_id": bundle["company_id"], "as_of": AS_OF,
        "generation_id": bundle["generation_id"],
        "company_profile": {
            "legal_name": "虚构企业一号（测试专用）",
            "business_role": "synthetic_purchase_only",
            "identity_status": "SYNTHETIC_TEST_ONLY",
        },
        "risk_paths": [{
            "risk_path_id": "SYN_RISK_PATH_001",
            "commodity_id": "SYNTHETIC_COMMODITY_001",
            "adverse_price_direction": "UP",
            "business_relation": "unfixed_raw_material_purchase",
            "evidence_refs": [SOURCE_ID],
            "evidence_status": "SYNTHETIC_TEST_ONLY",
        }],
        "source_refs": [SOURCE_ID], "data_gaps": [],
    }
    exposure = bundle["exposure_inputs"][0]
    exposure["business_legs"][0]["fields"]["price_formula"] = _field({
        "expression_kind": "REFERENCE_PLUS_BASIS",
        "expression": {
            "op": "ADD", "unit": "CNY/tonne", "currency": "CNY",
            "args": [
                {"op": "MARKET_REF", "ref_id": "SYN_FUTURE_PRICE",
                 "unit": "CNY/tonne", "currency": "CNY"},
                {"op": "MARKET_REF", "ref_id": "SYN_BASIS_PRICE",
                 "unit": "CNY/tonne", "currency": "CNY"},
            ],
        },
        "result_unit": "CNY/tonne", "result_currency": "CNY",
        "rounding_rule": "NONE",
    }, "OBJECT", "CNY/tonne", "CNY")
    exposure["fields"]["existing_protections_assertion"] = _field(
        "NONE_IN_SYNTHETIC_CASE", "STRING")
    exposure["fields"]["inventory_records"] = _field({
        "as_of": AS_OF, "quantity": 0, "unit": "tonne",
        "remaining_obligation": 0, "settled_flows": [],
    }, "OBJECT")
    constraints = bundle["enterprise_constraints"]
    constraints["premium_budget"] = _field(500000, "NUMBER", "CNY", "CNY")
    constraints["margin_and_liquidity_limit"] = _field({
        "available_cny": 1000000, "maximum_margin_cny": 600000,
        "simulation_only": True,
    }, "OBJECT", "CNY", "CNY")
    constraints["operational_limit"] = _field({
        "physical_delivery_allowed": False,
        "cash_settlement_allowed": True,
        "rebalancing_frequency": "NONE",
    }, "OBJECT")
    constraints["approval_rule"] = _field({
        "status": "TEST_APPROVED_SIMULATION_ONLY",
        "allowed_product": "VANILLA_OPTION",
    }, "OBJECT")

    # B: same-time quote snapshot and same-axis vintage-aware test history.
    snapshot = bundle["market_snapshots"][0]
    snapshot["quotes"].extend([
        _quote("SYN_SPOT_PRICE", "SYN_SPOT_001", 101000,
               "CNY/tonne", "PRICE", "SPOT_PROXY"),
        _quote("SYN_BASIS_PRICE", "SYN_BASIS_001", 1000,
               "CNY/tonne", "PRICE", "SPOT_MINUS_FUTURE"),
        _set_bid_ask(_quote("SYN_OPTION_BID", "SYN_CALL_001", 5400,
                            "CNY/tonne", "PRICE", "PREMIUM"), "BID", 100),
        _set_bid_ask(_quote("SYN_OPTION_ASK", "SYN_CALL_001", 5600,
                            "CNY/tonne", "PRICE", "PREMIUM"), "ASK", 100),
        _quote("SYN_FEE_PER_LOT", "SYN_CALL_001", 5,
               "CNY/lot", "PRICE", "EXCHANGE_FEE"),
        _quote("SYN_MARGIN_RATE", "SYN_FUTURE_001", 0.12,
               "fraction", "PRICE", "MARGIN_RATE"),
    ])
    bundle["history_sets"] = [
        _history("SYN_FUTURE_HISTORY", (90000, 94000, 98000, 102000, 100000),
                 "CNY/tonne", "SYN_FUTURE_001"),
        _history("SYN_SPOT_HISTORY", (91000, 95000, 99000, 103000, 101000),
                 "CNY/tonne", "SYN_SPOT_001"),
        _history("SYN_BASIS_HISTORY", (1000, 1000, 1000, 1000, 1000),
                 "CNY/tonne", "SYN_BASIS_001"),
        _history("SYN_OPTION_BID_HISTORY", (4600, 4800, 5100, 5500, 5400),
                 "CNY/tonne", "SYN_CALL_001"),
        _history("SYN_OPTION_ASK_HISTORY", (4800, 5000, 5300, 5700, 5600),
                 "CNY/tonne", "SYN_CALL_001"),
        _history("SYN_VOL_HISTORY", (0.18, 0.19, 0.21, 0.22, 0.20),
                 "annual_fraction", "SYN_CALL_001"),
        _history("SYN_DISCOUNT_HISTORY", (0.985, 0.984, 0.982, 0.979, 0.98),
                 "fraction", "SYN_CNY_DISCOUNT"),
        _history("SYN_DEPTH_HISTORY", (120, 110, 105, 90, 100),
                 "lot", "SYN_CALL_001"),
        _history("SYN_MARGIN_HISTORY", (0.10, 0.10, 0.11, 0.12, 0.12),
                 "fraction", "SYN_FUTURE_001"),
        _history("SYN_FEE_HISTORY", (5, 5, 5, 5, 5),
                 "CNY/lot", "SYN_CALL_001"),
    ]
    bundle["stress_boundaries"] = [
        _stress("SYN_FUTURE_PRICE", 120000, "CNY/tonne"),
        _stress("SYN_OPTION_VOL", 0.35, "annual_fraction"),
        _stress("SYN_SPOT_FUTURE_BASIS", 5000, "CNY/tonne"),
        _stress("SYN_OPTION_DEPTH", 50, "lot"),
        _stress("SYN_MARGIN_RATE", 0.18, "fraction"),
    ]

    # C: complete economic terms and a clearly fictional contracting context.
    term = bundle["terms_catalog"][0]
    term_fields = term["fields"]
    term_fields["premium_and_fees"] = _field({
        "premium_quote_ref": "SYN_OPTION_ASK",
        "theoretical_price_is_not_market_quote": True,
        "premium_payment_date": "2030-01-02",
        "fee_quote_ref": "SYN_FEE_PER_LOT",
    }, "OBJECT")
    term_fields["disruption_rule"] = _field({
        "missing_fixing": "SUSPEND_VALUATION",
        "trading_halt": "SUSPEND_VALUATION",
        "no_implicit_fallback": True,
    }, "OBJECT")
    term_fields["contract_multiplier"] = _field(1, "NUMBER", "tonne/lot")
    term_fields["settlement_rule"] = _field({
        "kind": "CASH", "currency": "CNY",
        "settlement_price_ref": "SYN_FUTURE_PRICE",
    }, "OBJECT")
    context = bundle["contracting_contexts"][0]["fields"]
    replacements = {
        "venue_or_master_agreement": ("SYNTHETIC_EXCHANGE_RULES_V1", "STRING"),
        "governing_law": ("SYNTHETIC_TEST_RULES_ONLY", "STRING"),
        "dispute_resolution": ("SYNTHETIC_TEST_REVIEW", "STRING"),
        "contract_language": ("zh-CN", "STRING"),
        "effective_and_termination": (
            {"effective": "2030-01-01", "expiry": "2030-07-01"}, "OBJECT"),
        "notice_rule": ({"exercise_notice": "SYNTHETIC_EXCHANGE_AUTO"}, "OBJECT"),
        "settlement_account": ("SYNTHETIC_ACCOUNT_NO_REAL_FUNDS", "STRING"),
        "delivery_arrangement": ("CASH_ONLY", "STRING"),
        "tax_and_fees": ({"fee_quote_ref": "SYN_FEE_PER_LOT",
                           "tax_assumption": "ZERO_TEST_ONLY"}, "OBJECT"),
        "early_termination": ("NONE_IN_TEST_CASE", "STRING"),
        "signing_authority": ("TEST_ONLY_NOT_LEGAL_AUTHORITY", "STRING"),
        "internal_approval": ("TEST_APPROVED_SIMULATION_ONLY", "STRING"),
    }
    for name, (value, kind) in replacements.items():
        context[name] = _field(value, kind)
    context["counterparty"] = _not_applicable()
    context["confirmation_template"] = _not_applicable()
    context["collateral_rule"] = _not_applicable()
    bundle["reference_ids"] = sorted({
        SOURCE_ID, "SYN_RISK_PATH_001", term["term_id"],
        term["contracting_context_ref"],
        *(quote["quote_id"] for quote in snapshot["quotes"]),
        *(item["history_set_id"] for item in bundle["history_sets"]),
    })
    bundle["source_refs"][0]["published_at"] = "2029-12-31T17:00:00+08:00"
    bundle["source_refs"][0]["obtained_at"] = "2029-12-31T17:00:00+08:00"
    bundle["input_hash"] = _digest(bundle)
    return fixture


def _all_claims(value):
    if isinstance(value, dict):
        if "field_status" in value:
            yield value
        for nested in value.values():
            yield from _all_claims(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from _all_claims(nested)


def audit_complete_fixture(fixture: dict) -> dict:
    """Check data readiness only; do not claim a Derivative model run."""
    issues = []
    manifest = fixture.get("manifest", {})
    bundle = fixture.get("input_bundle", {})
    case = fixture.get("risk_case_bundle", {})
    if manifest.get("classification") != "SYNTHETIC_TEST_ONLY":
        issues.append("SYNTHETIC_LABEL_MISSING")
    if (case.get("bundle_id") != bundle.get("case_bundle_id") or
            case.get("company_id") != bundle.get("company_id") or
            case.get("task_id") != bundle.get("task_id") or
            case.get("generation_id") != bundle.get("generation_id")):
        issues.append("CASE_IDENTITY_MISMATCH")
    risk_path = case.get("risk_paths", [{}])[0]
    exposure = bundle.get("exposure_inputs", [{}])[0]
    if (risk_path.get("risk_path_id") != exposure.get("risk_path_id") or
            risk_path.get("commodity_id") != exposure.get("commodity_id") or
            risk_path.get("adverse_price_direction") != "UP"):
        issues.append("RISK_PATH_MISMATCH")
    if bundle.get("input_hash") != _digest(bundle):
        issues.append("INPUT_HASH_MISMATCH")
    term = bundle.get("terms_catalog", [{}])[0]
    term_fields = term.get("fields", {})
    if term_fields.get("strike", {}).get("value") is None:
        issues.append("STRIKE_UNKNOWN")
    if any(claim.get("field_status") == "UNKNOWN"
           for claim in _all_claims(bundle)):
        issues.append("UNKNOWN_SELECTED_PATH_FIELD")
    if bundle.get("data_gaps"):
        issues.append("DATA_GAPS_REMAIN")
    try:
        decision = accept_input_bundle(validation_projection(fixture))
        issues.extend(decision.codes)
    except (KeyError, TypeError, ValueError):
        issues.append("INPUT_PROJECTION_INVALID")
    snapshot = bundle.get("market_snapshots", [{}])[0]
    quote_map = {q.get("quote_id"): q for q in snapshot.get("quotes", [])}
    required_quotes = ("SYN_FUTURE_PRICE", "SYN_OPTION_VOL",
                       "SYN_DISCOUNT_FACTOR", "SYN_OPTION_BID",
                       "SYN_OPTION_ASK", "SYN_SPOT_PRICE",
                       "SYN_BASIS_PRICE")
    if any(key not in quote_map for key in required_quotes):
        issues.append("REQUIRED_QUOTE_MISSING")
    if all(key in quote_map for key in required_quotes):
        quoted = lambda key: quote_map[key]["fields"]["price_or_volatility"]["value"]
        future_code = quote_map["SYN_FUTURE_PRICE"]["fields"][
            "quote_convention"]["value"]["instrument_ref"]
        if term.get("underlying_refs") != [future_code]:
            issues.append("UNDERLYING_REFERENCE_MISMATCH")
        if quoted("SYN_SPOT_PRICE") - quoted("SYN_FUTURE_PRICE") != quoted(
                "SYN_BASIS_PRICE"):
            issues.append("BASIS_MISMATCH")
        if quoted("SYN_OPTION_BID") > quoted("SYN_OPTION_ASK"):
            issues.append("BID_ASK_INVERTED")
    for quote in snapshot.get("quotes", []):
        if quote.get("fields", {}).get("price_or_volatility", {}).get(
                "observed_at") != snapshot.get("observed_at"):
            issues.append("MARKET_TIME_MISMATCH")
            break
    if "SYN_OPTION_ASK" in quote_map:
        ask = quote_map["SYN_OPTION_ASK"]
        quantity = term_fields.get("notional_schedule", {}).get(
            "value", {}).get("rows", [{}])[0].get("quantity")
        multiplier = term_fields.get("contract_multiplier", {}).get("value")
        ask_value = ask["fields"]["price_or_volatility"]["value"]
        depth = ask["fields"]["quoted_quantity"]["value"]
        budget = bundle.get("enterprise_constraints", {}).get(
            "premium_budget", {}).get("value")
        if (not all(isinstance(x, (int, float)) for x in
                    (quantity, multiplier, ask_value, depth, budget)) or
                multiplier <= 0 or depth < quantity / multiplier or
                ask_value * quantity > budget):
            issues.append("PREMIUM_OR_DEPTH_INSUFFICIENT")
    histories = bundle.get("history_sets", [])
    if len(histories) < 5:
        issues.append("HISTORY_SET_MISSING")
    history_dates = []
    for series in histories:
        dates = set()
        for row in series.get("observations", []):
            dates.add(row.get("observed_at"))
            if not (isinstance(row.get("observed_at"), str) and
                    isinstance(row.get("available_at"), str) and
                    row["observed_at"] <= row["available_at"] <= bundle.get("as_of", "")):
                issues.append("HISTORY_LOOKAHEAD")
        history_dates.append(dates)
    if history_dates and any(dates != history_dates[0] for dates in history_dates):
        issues.append("HISTORY_DATES_MISMATCH")
    series_map = {item.get("history_set_id"): item for item in histories}
    snapshot_matches = {
        "SYN_FUTURE_HISTORY": ("SYN_FUTURE_PRICE", "price_or_volatility"),
        "SYN_SPOT_HISTORY": ("SYN_SPOT_PRICE", "price_or_volatility"),
        "SYN_BASIS_HISTORY": ("SYN_BASIS_PRICE", "price_or_volatility"),
        "SYN_OPTION_BID_HISTORY": ("SYN_OPTION_BID", "price_or_volatility"),
        "SYN_OPTION_ASK_HISTORY": ("SYN_OPTION_ASK", "price_or_volatility"),
        "SYN_VOL_HISTORY": ("SYN_OPTION_VOL", "price_or_volatility"),
        "SYN_DISCOUNT_HISTORY": ("SYN_DISCOUNT_FACTOR", "price_or_volatility"),
        "SYN_DEPTH_HISTORY": ("SYN_OPTION_ASK", "quoted_quantity"),
        "SYN_MARGIN_HISTORY": ("SYN_MARGIN_RATE", "price_or_volatility"),
        "SYN_FEE_HISTORY": ("SYN_FEE_PER_LOT", "price_or_volatility"),
    }
    for series_id, (quote_id, field_name) in snapshot_matches.items():
        series = series_map.get(series_id)
        quote = quote_map.get(quote_id)
        if series is None or quote is None or not series.get("observations"):
            issues.append("HISTORY_SNAPSHOT_MISMATCH")
            continue
        latest = series["observations"][-1]["value"]["value"]
        current = quote["fields"][field_name]["value"]
        if latest != current:
            issues.append("HISTORY_SNAPSHOT_MISMATCH")
    if not histories or len(histories[0].get("observations", [])) < 3:
        issues.append("HISTORY_TOO_SHORT_FOR_TEST")
    return {
        "classification": "SYNTHETIC_TEST_ONLY",
        "status": ("DATA_READY_FOR_SIMULATED_SINGLE_OPTION_PATH"
                   if not issues else "DATA_NOT_READY"),
        "issues": sorted(set(issues)),
        "counts": {
            "business_legs": len(exposure.get("business_legs", [])),
            "market_quotes": len(snapshot.get("quotes", [])),
            "history_sets": len(histories),
            "history_observations": sum(len(x.get("observations", [])) for x in histories),
            "stress_factors": len(bundle.get("stress_boundaries", [])),
            "unknown_fields": sum(x.get("field_status") == "UNKNOWN"
                                  for x in _all_claims(bundle)),
        },
        "does_not_certify": ["full_exposure_engine", "term_to_model_adapter",
                             "independent_model_validation", "DerivativesBundle"],
    }


def build_complete_negative_fixtures() -> dict:
    """Four independently reusable defects applied to the complete input."""
    baseline = build_complete_fixture()
    variants = {}
    identity = copy.deepcopy(baseline)
    identity["risk_case_bundle"]["company_id"] = "OTHER_SYNTHETIC_COMPANY"
    variants["case_identity_mismatch"] = identity

    strike = copy.deepcopy(baseline)
    strike_claim = strike["input_bundle"]["terms_catalog"][0]["fields"]["strike"]
    strike_claim["value"] = None
    strike_claim["field_status"] = "UNKNOWN"
    variants["strike_unknown"] = strike

    future = copy.deepcopy(baseline)
    future["input_bundle"]["history_sets"][0]["observations"][0][
        "available_at"] = "2030-01-02T00:00:00+08:00"
    variants["history_lookahead"] = future

    spread = copy.deepcopy(baseline)
    ask = next(q for q in spread["input_bundle"]["market_snapshots"][0]
               ["quotes"] if q["quote_id"] == "SYN_OPTION_ASK")
    ask["fields"]["price_or_volatility"]["value"] = 5000
    variants["bid_ask_inverted"] = spread

    for name, fixture in variants.items():
        fixture["manifest"]["variant"] = name
        fixture["input_bundle"]["input_hash"] = _digest(fixture["input_bundle"])
    return variants


def main() -> None:
    fixture = build_complete_fixture()
    report = audit_complete_fixture(fixture)
    (HERE / "完整仿真输入.json").write_text(
        json.dumps(fixture, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (HERE / "完整数据核验.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    negative_dir = HERE / "完整反例输入"
    negative_dir.mkdir(exist_ok=True)
    negative_reports = {}
    for name, item in build_complete_negative_fixtures().items():
        (negative_dir / f"{name}.json").write_text(
            json.dumps(item, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        negative_reports[name] = audit_complete_fixture(item)
    (HERE / "完整反例核验.json").write_text(
        json.dumps(negative_reports, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
