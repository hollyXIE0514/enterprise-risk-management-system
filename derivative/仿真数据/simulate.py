"""Create isolated synthetic inputs and run existing Derivative gates/tools.

The canonical fixture deliberately uses SYNTHETIC_TEST_ONLY, which the
production v2 contract rejects. An in-memory projection exercises the current
contract without writing a misleading production-shaped input to disk.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.derivative.exposure_quantity import partition_unfixed_quantity
from app.derivative.input_acceptance import accept_input_bundle
from app.derivative.cashflow_ledger import Cashflow
from app.derivative.pricing_analytic import price_black76
from app.derivative.scenario_analysis import Scenario, evaluate_scenarios


AS_OF = "2030-01-01T09:00:00+08:00"
OBSERVED = "2029-12-31T16:00:00+08:00"
SOURCE_ID = "SYNTHETIC_SOURCE_001"
PERMISSION_ID = "SYNTHETIC_PERMISSION_001"


def _digest(bundle: dict) -> str:
    contents = {key: value for key, value in bundle.items() if key != "input_hash"}
    raw = json.dumps(contents, sort_keys=True, ensure_ascii=False,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _field(value, value_type: str, unit: str | None = None,
           currency: str | None = None) -> dict:
    return {
        "value": value, "value_type": value_type, "unit": unit,
        "currency": currency, "observed_at": OBSERVED,
        "valid_from": None, "valid_to": None,
        "source_ref": SOURCE_ID, "verification_method": "SYNTHETIC_RULE_CHECK",
        "verification_status": "CHECKED", "field_status": "SYNTHETIC_TEST_ONLY",
        "permission_ref": PERMISSION_ID,
    }


def _unknown(value_type: str = "STRING") -> dict:
    return {
        "value": None, "value_type": value_type, "unit": None,
        "currency": None, "observed_at": None, "valid_from": None,
        "valid_to": None, "source_ref": None, "verification_method": None,
        "verification_status": "PENDING", "field_status": "UNKNOWN",
        "permission_ref": None,
    }


def _not_applicable() -> dict:
    item = _unknown()
    item["field_status"] = "NOT_APPLICABLE"
    item["verification_method"] = "NOT_USED_FOR_TEST_LONG_CALL"
    item["verification_status"] = "NOT_APPLICABLE"
    return item


def _schedule(quantity: float) -> dict:
    return {
        "schedule_kind": "ONE_PERIOD",
        "rows": [{"period_start": "2030-01-01", "period_end": "2030-07-01",
                  "quantity": quantity, "unit": "tonne", "status": "SYNTHETIC"}],
    }


def _quote(quote_id: str, instrument: str, value: float, unit: str,
           kind: str, quote_basis: str) -> dict:
    return {
        "quote_id": quote_id, "commodity_id": "SYNTHETIC_COMMODITY_001",
        "quote_kind": "INDICATIVE",
        "fields": {
            "price_or_volatility": _field(value, "NUMBER", unit),
            "quote_unit": _field(unit, "STRING"),
            "quote_currency": _field("CNY", "STRING"),
            "delivery_period": _field("2030-07", "STRING"),
            "bid_ask_side": _field("NONE", "STRING"),
            "quoted_quantity": _field(0, "NUMBER", "lot"),
            "quote_convention": _field({
                "instrument_ref": instrument, "quote_basis": quote_basis,
                "price_or_vol_kind": kind,
                "volatility_model": "LOGNORMAL" if kind == "VOLATILITY" else None,
                "tenor_or_expiry": "2030-07-01", "strike": 100000,
                "delivery_period": "2030-07", "bid_ask_side": "NONE",
            }, "OBJECT"),
            "trading_venue": _field("SYNTHETIC_VENUE", "STRING"),
            "market_state": _field("TEST_ONLY", "STRING"),
        },
    }


def build_fixture() -> dict:
    """Return a fresh, deterministic, fully fictional fixture and manifest."""
    purchase = {
        "leg_id": "SYN_PURCHASE_001", "side": "PURCHASE",
        "fields": {
            "quantity_schedule": _field(_schedule(100), "OBJECT", "tonne"),
            "price_formula": _field({
                "expression_kind": "REFERENCE", "expression": {
                    "op": "MARKET_REF", "ref_id": "SYN_FUTURE_PRICE",
                    "unit": "CNY/tonne", "currency": "CNY"},
                "result_unit": "CNY/tonne", "result_currency": "CNY",
                "rounding_rule": "NONE",
            }, "OBJECT", "CNY/tonne", "CNY"),
            "fixing_schedule": _field({"date": "2030-07-01"}, "OBJECT"),
            "delivery_schedule": _field({"date": "2030-07-01"}, "OBJECT"),
            "payment_schedule": _field({"date": "2030-07-02"}, "OBJECT"),
            "commodity_specification": _field("SYNTHETIC_GRADE", "STRING"),
            "currency": _field("CNY", "STRING"),
            "fixed_price_portion": _field(20, "NUMBER", "tonne"),
            "fixed_purchase_price": _field(100000, "NUMBER", "CNY/tonne", "CNY"),
            "price_pass_through_rule": _field({"fraction": 0}, "OBJECT"),
            "execution_status": _field("ORDERED", "STRING"),
            "basis_adjustment": _field(0, "NUMBER", "CNY/tonne", "CNY"),
        },
    }
    exposure_input = {
        "exposure_input_id": "SYN_EXPOSURE_INPUT_001",
        "risk_path_id": "SYN_RISK_PATH_001",
        "commodity_id": "SYNTHETIC_COMMODITY_001",
        "business_legs": [purchase], "existing_protections": [],
        "fields": {
            "commodity_specification": _field("SYNTHETIC_GRADE", "STRING"),
            "region": _field("SYNTHETIC_REGION", "STRING"),
            "evaluation_period": _field("2030-01-01/2030-07-01", "STRING"),
            "quantity_uncertainty": _field("NONE_IN_FIXTURE", "STRING"),
            "natural_hedge": _field(0, "NUMBER", "tonne"),
            "risk_transmission": _field("PURCHASE_PRICE_UP", "STRING"),
            "inventory_records": _field({"quantity": 0, "unit": "tonne"}, "OBJECT"),
            "price_pass_through_rule": _field({"fraction": 0}, "OBJECT"),
        },
    }
    payoff = {
        "expression_kind": "PAYOFF", "expression": {
            "op": "POSITIVE_PART", "unit": "CNY/tonne", "currency": "CNY",
            "args": [{"op": "SUBTRACT", "unit": "CNY/tonne", "currency": "CNY",
                      "args": [
                          {"op": "MARKET_REF", "ref_id": "SYN_FUTURE_PRICE",
                           "unit": "CNY/tonne", "currency": "CNY"},
                          {"op": "CONSTANT", "value": 100000,
                           "unit": "CNY/tonne", "currency": "CNY"},
                      ]}]},
        "result_unit": "CNY/tonne", "result_currency": "CNY",
        "rounding_rule": "NONE",
    }
    term = {
        "term_id": "SYN_CALL_001", "term_version": "1",
        "product_code": "VANILLA_OPTION", "venue_type": "EXCHANGE",
        "contracting_context_ref": "SYN_CONTEXT_001",
        "underlying_refs": ["SYN_FUTURE_001"], "feature_ids": [],
        "fields": {
            "notional_schedule": _field(_schedule(80), "OBJECT", "tonne"),
            "underlying_index": _field({
                "underlying_kind": "FUTURE",
                "commodity_id": "SYNTHETIC_COMMODITY_001",
                "source_code": "SYN_FUTURE_001", "delivery_period": "2030-07",
                "quote_unit": "CNY/tonne", "currency": "CNY",
                "timezone": "+08:00",
            }, "OBJECT"),
            "fixing_rule": _field({"source": "SYN_FUTURE_PRICE"}, "OBJECT"),
            "observation_schedule": _field({
                "monitoring_kind": "DISCRETE", "times": ["2030-07-01T16:00:00+08:00"],
                "price_source_ref": "SYN_FUTURE_PRICE",
                "boundary_equality_rule": "INCLUSIVE",
            }, "OBJECT"),
            "payoff_definition": _field(payoff, "OBJECT", "CNY/tonne", "CNY"),
            "exercise_rule": _field({
                "style": "EUROPEAN", "exercise_times": ["2030-07-01T16:00:00+08:00"],
                "deadline": "2030-07-01T16:00:00+08:00",
                "exercise_quantity_rule": "FULL",
                "resulting_position_ref": "SYN_FUTURE_001",
            }, "OBJECT"),
            "settlement_rule": _field("CASH", "STRING"),
            "payment_schedule": _field({"date": "2030-07-02"}, "OBJECT"),
            "delivery_rule": _not_applicable(),
            "premium_and_fees": _unknown("OBJECT"),
            "margin_or_collateral_rule": _not_applicable(),
            "disruption_rule": _unknown("OBJECT"),
            "option_type": _field("CALL", "STRING"),
            "strike": _field(100000, "NUMBER", "CNY/tonne", "CNY"),
            "time_to_expiry": _field(0.5, "NUMBER", "year"),
        },
        "events": [
            {"event_id": "SYN_FIXING", "event_type": "FIXING", "sequence": 1,
             "depends_on_event_ids": [], "schedule_ref": "observation_schedule",
             "rule_ref": "fixing_rule"},
            {"event_id": "SYN_PAYOFF", "event_type": "PAYOFF", "sequence": 2,
             "depends_on_event_ids": ["SYN_FIXING"],
             "schedule_ref": "payment_schedule", "rule_ref": "payoff_definition"},
        ],
        "source_ref": SOURCE_ID, "permission_ref": PERMISSION_ID,
    }
    context_fields = {name: _unknown() for name in (
        "counterparty", "venue_or_master_agreement", "confirmation_template",
        "governing_law", "dispute_resolution", "contract_language",
        "effective_and_termination", "notice_rule", "settlement_account",
        "delivery_arrangement", "tax_and_fees", "collateral_rule",
        "early_termination", "signing_authority", "internal_approval")}
    context_fields["signing_entity"] = _field("SYNTHETIC_COMPANY_001", "STRING")
    bundle = {
        "kind": "DerivativeInputBundle", "schema_version": "2.0",
        "bundle_id": "SYN_INPUT_BUNDLE_001", "task_id": "SYN_TASK_001",
        "company_id": "SYNTHETIC_COMPANY_001", "case_bundle_id": "SYN_CASE_001",
        "as_of": AS_OF, "generation_id": "SYN_GENERATION_001",
        "input_version": 1, "input_hash": "", "producer_node": "RISKCASE",
        "reference_ids": [SOURCE_ID, "SYN_RISK_PATH_001", "SYN_CALL_001"],
        "exposure_inputs": [exposure_input], "terms_catalog": [term],
        "market_snapshots": [{
            "market_snapshot_id": "SYN_MARKET_001", "observed_at": OBSERVED,
            "quotes": [
                _quote("SYN_FUTURE_PRICE", "SYN_FUTURE_001", 100000,
                       "CNY/tonne", "PRICE", "SETTLEMENT"),
                _quote("SYN_OPTION_VOL", "SYN_CALL_001", 0.2,
                       "annual_fraction", "VOLATILITY", "IMPLIED"),
                _quote("SYN_DISCOUNT_FACTOR", "SYN_CNY_DISCOUNT", 0.98,
                       "fraction", "PRICE", "DISCOUNT_FACTOR"),
            ],
        }],
        "history_sets": [], "stress_boundaries": [{
            "risk_factor": _field("SYN_FUTURE_PRICE", "STRING"),
            "scenario_kind": _field("STRESS", "STRING"),
            "boundary_or_event": _field(120000, "NUMBER", "CNY/tonne", "CNY"),
            "applicable_period": _field("2030-07", "STRING"),
            "joint_move_rule": _not_applicable(),
        }],
        "enterprise_constraints": {
            "risk_objective": _field("LIMIT_PURCHASE_COST", "STRING"),
            "management_horizon": _field("2030-07", "STRING"),
            "allowed_and_prohibited_products": _field(
                {"allowed": ["VANILLA_OPTION"], "prohibited": []}, "OBJECT"),
            "premium_budget": _unknown("NUMBER"),
            "margin_and_liquidity_limit": _unknown("NUMBER"),
            "counterparty_limit": _not_applicable(),
            "operational_limit": _unknown("OBJECT"),
            "approval_rule": _unknown("OBJECT"),
        },
        "contracting_contexts": [{
            "context_id": "SYN_CONTEXT_001", "venue_type": "EXCHANGE",
            "counterparty_id": None, "fields": context_fields,
        }],
        "source_refs": [{
            "source_record_id": SOURCE_ID, "source_id": "SELF_GENERATED_TEST",
            "version": "1", "location": "仿真数据/simulate.py",
            "published_at": OBSERVED, "obtained_at": OBSERVED,
            "permission_ref": PERMISSION_ID,
        }],
        "permission_records": [{
            "permission_id": PERMISSION_ID, "acquire": "ALLOWED",
            "retain": "ALLOWED", "internal_calculation": "ALLOWED",
            "model_transfer": "ALLOWED", "report_display": "ALLOWED",
            "export": "ALLOWED",
        }],
        "data_gaps": [],
    }
    bundle["input_hash"] = _digest(bundle)
    return {
        "manifest": {
            "classification": "SYNTHETIC_TEST_ONLY", "generator_version": "1",
            "scenario_id": "SYN_SINGLE_PURCHASE_LONG_CALL",
            "as_of": AS_OF, "scope": "local_derivative_tool_verification",
            "real_company_or_market_data_used": False,
        },
        "risk_case_context": {
            "case_bundle_id": "SYN_CASE_001", "company_id": "SYNTHETIC_COMPANY_001",
            "risk_path_id": "SYN_RISK_PATH_001",
            "adverse_price_direction": "UP",
        },
        "input_bundle": bundle,
    }


def validation_projection(fixture: dict) -> dict:
    """Create an ephemeral v2-compatible projection; preserve original labels."""
    if fixture.get("manifest", {}).get("classification") != "SYNTHETIC_TEST_ONLY":
        raise ValueError("only synthetic fixtures may use the test projection")
    bundle = copy.deepcopy(fixture["input_bundle"])

    def convert(value):
        if isinstance(value, dict):
            if value.get("field_status") == "SYNTHETIC_TEST_ONLY":
                value["field_status"] = "USER_PROVIDED_UNCORROBORATED"
            for nested in value.values():
                convert(nested)
        elif isinstance(value, list):
            for nested in value:
                convert(nested)

    convert(bundle)
    bundle["input_hash"] = _digest(bundle)
    return bundle


def verify_fixture(fixture: dict, *, expected_generation_id: str | None = None) -> dict:
    """Exercise repository gates and bounded tools; never certify full flow."""
    result = {"classification": "SYNTHETIC_TEST_ONLY",
              "status": "PARTIAL_SIMULATION_VERIFIED", "checks": {},
              "issues": [], "unconnected_stages": [
                  "full_exposure_determination", "runtime_term_mapping",
                  "model_run_validation", "derivatives_bundle_assembly",
              ]}
    try:
        projected = validation_projection(fixture)
    except (KeyError, TypeError, ValueError) as error:
        result["status"] = "INPUT_REJECTED"
        result["issues"].append(str(error))
        return result
    decision = accept_input_bundle(
        projected, expected_generation_id=expected_generation_id)
    if not decision.accepted:
        result["status"] = "INPUT_REJECTED"
        result["issues"] = sorted(set(decision.codes))
        return result
    result["checks"]["test_only_input_projection_accepted"] = True
    bundle = fixture["input_bundle"]
    if fixture["risk_case_context"].get("adverse_price_direction") != "UP":
        result["status"] = "DIRECTION_CONFLICT"
        result["issues"].append("DIRECTION_CONFLICT")
        return result
    leg = bundle["exposure_inputs"][0]["business_legs"][0]
    total_field = leg["fields"]["quantity_schedule"]
    locked_field = leg["fields"]["fixed_price_portion"]
    total = (total_field["value"]["rows"][0]["quantity"]
             if total_field["value"] is not None else None)
    partition = partition_unfixed_quantity(
        total, locked_field["value"], total_unit="tonne" if total is not None else None,
        locked_unit=locked_field["unit"])
    if partition.status != "DETERMINED":
        result["issues"].extend(partition.gap_codes)
        result["status"] = "INPUT_GAP"
        return result
    result["checks"]["pre_net_unfixed_tonnes"] = partition.unfixed_quantity
    snapshot = bundle["market_snapshots"][0]
    quotes = {q["quote_id"]: q for q in snapshot["quotes"]}
    if any(q["fields"]["price_or_volatility"]["observed_at"] !=
           snapshot["observed_at"] for q in quotes.values()):
        result["status"] = "VALUATION_SUSPENDED"
        result["issues"].append("MARKET_TIME_MISMATCH")
        return result
    term = bundle["terms_catalog"][0]["fields"]
    for field_name, issue_code in (
            ("payoff_definition", "PAYOFF_DEFINITION_UNKNOWN"),
            ("strike", "STRIKE_UNKNOWN"),
            ("option_type", "OPTION_TYPE_UNKNOWN"),
            ("time_to_expiry", "EXPIRY_UNKNOWN")):
        if term[field_name]["value"] is None:
            result["issues"].append(issue_code)
    if result["issues"]:
        result["status"] = "VALUATION_SUSPENDED"
        return result
    vol_claim = quotes["SYN_OPTION_VOL"]["fields"]["price_or_volatility"]
    if vol_claim["value"] is None:
        result["issues"].append("VOLATILITY_UNKNOWN")
        result["status"] = "VALUATION_SUSPENDED"
        return result
    price = price_black76(
        quotes["SYN_FUTURE_PRICE"]["fields"]["price_or_volatility"]["value"],
        term["strike"]["value"], vol_claim["value"],
        term["time_to_expiry"]["value"],
        quotes["SYN_DISCOUNT_FACTOR"]["fields"]["price_or_volatility"]["value"],
        term["option_type"]["value"],
    )
    result["checks"]["atm_call_price_cny_per_tonne"] = round(price, 6)
    fixed_quantity = locked_field["value"]
    fixed_price = leg["fields"]["fixed_purchase_price"]["value"]
    strike = term["strike"]["value"]
    premium = price * partition.unfixed_quantity

    def flows(factors):
        simulated_price = factors["SYN_FUTURE_PRICE"]
        floating = partition.unfixed_quantity
        return [
            Cashflow("SYN_BUSINESS", SOURCE_ID, date(2030, 7, 2), "CNY",
                     "BUSINESS", -(fixed_quantity * fixed_price +
                                   floating * simulated_price)),
            Cashflow("SYN_HEDGE", "SYN_CALL_001", date(2030, 7, 2), "CNY",
                     "NEW_STRATEGY", floating * max(simulated_price - strike, 0)),
            Cashflow("SYN_PREMIUM", "SYN_CALL_001", date(2030, 1, 1), "CNY",
                     "PREMIUM", -premium),
        ]

    boundary = bundle["stress_boundaries"][0]["boundary_or_event"]["value"]
    evaluated = evaluate_scenarios([
        Scenario("SYN_BASE", "BASE", {"SYN_FUTURE_PRICE": 100000}),
        Scenario("SYN_STRESS_UP", "STRESS", {"SYN_FUTURE_PRICE": boundary}),
    ], flows)
    stress = next(item for item in evaluated if item.scenario_id == "SYN_STRESS_UP")
    result["checks"]["stress_baseline_cny"] = round(stress.pnl.baseline_net, 6)
    result["checks"]["stress_adopted_cny"] = round(stress.pnl.adopted_net, 6)
    return result


def build_negative_fixtures() -> dict:
    """Return independent, deterministic single-defect synthetic inputs."""
    variants = {}
    missing = build_fixture()
    quantity = missing["input_bundle"]["exposure_inputs"][0]["business_legs"][0]["fields"]["quantity_schedule"]
    quantity["value"] = None
    quantity["field_status"] = "UNKNOWN"
    variants["missing_quantity"] = missing

    denied = build_fixture()
    denied["input_bundle"]["permission_records"][0]["internal_calculation"] = "DENIED"
    variants["permission_denied"] = denied

    volatility = build_fixture()
    vol_field = volatility["input_bundle"]["market_snapshots"][0]["quotes"][1]["fields"]["price_or_volatility"]
    vol_field["value"] = None
    vol_field["field_status"] = "UNKNOWN"
    variants["missing_volatility"] = volatility

    terms = build_fixture()
    payoff = terms["input_bundle"]["terms_catalog"][0]["fields"]["payoff_definition"]
    payoff["value"] = None
    payoff["field_status"] = "UNKNOWN"
    variants["missing_payoff_definition"] = terms

    conflict = build_fixture()
    conflict["risk_case_context"]["adverse_price_direction"] = "DOWN"
    variants["direction_conflict"] = conflict

    future = build_fixture()
    future["input_bundle"]["market_snapshots"][0]["observed_at"] = "2030-01-02T00:00:00+08:00"
    variants["future_market_snapshot"] = future

    mixed = build_fixture()
    mixed["input_bundle"]["market_snapshots"][0]["quotes"][1]["fields"]["price_or_volatility"]["observed_at"] = "2029-12-30T16:00:00+08:00"
    variants["mixed_quote_times"] = mixed

    stale = build_fixture()
    stale["manifest"]["expected_generation_id"] = "SYN_GENERATION_002"
    variants["stale_generation"] = stale
    for name, fixture in variants.items():
        fixture["manifest"]["variant"] = name
        fixture["input_bundle"]["input_hash"] = _digest(fixture["input_bundle"])
    return variants


def build_negative_reports() -> dict:
    """Run each stored negative fixture against the local test harness."""
    return {
        name: verify_fixture(
            fixture,
            expected_generation_id=fixture["manifest"].get("expected_generation_id"),
        )
        for name, fixture in build_negative_fixtures().items()
    }


def main() -> None:
    folder = Path(__file__).resolve().parent
    fixture = build_fixture()
    report = verify_fixture(fixture)
    (folder / "仿真输入.json").write_text(
        json.dumps(fixture, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (folder / "核验结果.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    negative_folder = folder / "反例输入"
    negative_folder.mkdir(exist_ok=True)
    for name, item in build_negative_fixtures().items():
        (negative_folder / f"{name}.json").write_text(
            json.dumps(item, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
    (folder / "反例核验.json").write_text(
        json.dumps(build_negative_reports(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
