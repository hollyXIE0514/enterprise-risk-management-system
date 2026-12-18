"""Write a test-labeled v2-shaped output for the deliberately planned route."""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "backend")]

from app.derivative.bundle_output import prepare_suspended_bundle
from app.derivative.contract_preparation import prepare_contract_draft
from app.derivative.exposure_assessment import assess_affine_exposure
from app.derivative.gates import load_gate_catalogs
from app.derivative.proposals import parse_llm_candidates
from app.derivative.scenario_analysis import CandidateScenarioResult
from app.derivative.selection import (
    ComplexityComponents, EvaluationProtocol, StrategyEvaluation,
    select_checked_strategies,
)
from app.derivative.schema_validation import load_bundle_schema, validate_schema
from enterprise_case import build_enterprise_case
from simulate import validation_projection


def build_test_output() -> dict:
    fixture = build_enterprise_case()
    projected = validation_projection(fixture)
    assessment = assess_affine_exposure(
        projected, reference_id="SYN_FUTURE_PRICE",
        underlying_ref="SYN_FUTURE_001")
    group = projected["exposure_inputs"][0]
    catalogs = load_gate_catalogs()
    model_proposal = {
        "term_ids": ["SYN_NEW_FUTURE_001"],
        "pricing_model_id": "deterministic_cashflow",
        "numerical_method_id": "discounted_cashflow",
        "applicability_rule_id": "LINEAR_DCF",
        "assumptions": [], "rationale": "synthetic contractual cash flows",
        "catalog_version": catalogs.model_version,
        "rules_version": catalogs.route_version,
    }
    candidate = {
        "proposal_id": "PROPOSAL_SYN_NEW_FUTURE_001",
        "exposure_id": "DERIVED_" + group["exposure_input_id"],
        "product_code": "COMMODITY_LINEAR", "strategy_term_id": None,
        "term_ids": ["SYN_NEW_FUTURE_001"],
        "suitability_reason": "fixed synthetic test candidate",
        "model_proposals": [model_proposal],
    }
    parsed = parse_llm_candidates(
        [candidate], {candidate["exposure_id"]},
        {"SYN_NEW_FUTURE_001"}, catalogs)
    output = prepare_suspended_bundle(
        projected, assessment, proposed_term_id="SYN_NEW_FUTURE_001",
        adverse_price_direction="UP", reason="ROUTE_PLANNED",
        model_proposal=model_proposal)
    output["classification"] = "SYNTHETIC_TEST_ONLY"
    output["test_projection_from"] = "单企业业务基线.json"
    output["candidate_origin"] = "FIXED_SYNTHETIC_TEST_CANDIDATE"
    output["candidate_intake_status"] = parsed[0].status
    draft, contract_gate = prepare_contract_draft(
        projected, candidate["exposure_id"], candidate["proposal_id"],
        [{"leg_id": "SYN_NEW_FUTURE_CONTRACT_LEG",
          "term_id": "SYN_NEW_FUTURE_001", "term_version": "1",
          "position_side": "LONG",
          "field_bindings": {
              "underlying": "underlying_index",
              "quantity_schedule": "notional_schedule",
              "strike_or_fixed_price": "futures_entry_price",
              "payoff_definition": "payoff_definition",
              "observation_schedule": "observation_schedule",
              "exercise_rule": "exercise_rule",
              "settlement_rule": "settlement_rule",
              "premium_and_fees": "premium_and_fees",
          }}], catalogs, draft_id="SYN_FUTURE_DRAFT_001", draft_version="1")
    if contract_gate.accepted or draft["status"] != "CONTRACT_INCOMPLETE":
        raise ValueError("test-only contract should await semantic review")
    output["contract_drafts"].append(draft)
    output["validation_records"].append({
        "validation_record_id": "SYN_CONTRACT_GATE_001",
        "check_id": "CONTRACT_REVIEW_GATE",
        "status": "GAP", "target_id": draft["contract_draft_id"],
        "method_version": catalogs.contract_version,
        "reason": ",".join(contract_gate.codes),
    })
    scenario_set = fixture["scenario_set"]
    complexity = ComplexityComponents(1, 0, 2, 1, 0)
    selected = select_checked_strategies(
        EvaluationProtocol(
            "TEST_SELECTION_V1", projected["input_hash"],
            scenario_set["scenario_set_id"],
            tuple(row["scenario_id"] for row in scenario_set["scenarios"]),
            tuple(row["scenario_id"] for row in scenario_set["scenarios"]
                  if row["kind"] == "STRESS"), 0),
        [StrategyEvaluation(
            CandidateScenarioResult(candidate["proposal_id"], "SUSPENDED",
                                    complexity.as_tuple(), ()),
            projected["input_hash"], scenario_set["scenario_set_id"],
            complexity, ("ROUTE_NOT_ENABLED",), (), ())],
    )
    output["selection_test_result"] = {
        "selected_id": selected.selected_id,
        "excluded_ids": list(selected.excluded_ids),
        "protocol_version": selected.protocol_version,
        "scenario_set_id": selected.scenario_set_id,
        "input_hash": selected.input_hash,
    }
    output["recommendations"][0]["rank_trace"] = [{
        "proposal_id": candidate["proposal_id"],
        "selection_status": "EXCLUDED", "reason": "ROUTE_NOT_ENABLED",
    }]
    decision = validate_schema(output, load_bundle_schema())
    if not decision.accepted:
        raise ValueError("output schema rejected: " + str(decision.issues[:6]))
    return output


if __name__ == "__main__":
    (HERE / "单企业停估DerivativesBundle.json").write_text(
        json.dumps(build_test_output(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
