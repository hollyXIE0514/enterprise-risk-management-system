"""Fail-closed v2 output for a determined exposure with a suspended route.

The research calculation may exist in an isolated test harness. A planned
product route must still have no approved ModelRun or quantified recommendation.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
import hashlib
import json

from .data_requirements import DataNeed, build_supplement_requests
from .exposure_assessment import AffineExposure
from .gates import load_gate_catalogs, validate_model_proposal
from .input_acceptance import InputIdentity, accept_input_bundle


def _check_input_content(input_bundle: Mapping) -> None:
    """Verify the canonical test/input hash and existing acceptance gates."""
    try:
        content = {key: value for key, value in input_bundle.items()
                   if key != "input_hash"}
        payload = json.dumps(content, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":"), allow_nan=False)
        computed_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    except (TypeError, ValueError, AttributeError) as error:
        raise ValueError("input content cannot be hashed") from error
    if input_bundle.get("input_hash") != computed_hash:
        raise ValueError("input content hash mismatch")
    decision = accept_input_bundle(input_bundle)
    if not decision.accepted:
        raise ValueError("input bundle rejected: " + ",".join(decision.codes))


def prepare_suspended_bundle(
    input_bundle: Mapping, assessment: AffineExposure, *,
    proposed_term_id: str, adverse_price_direction: str, reason: str,
    model_proposal: Mapping | None = None,
) -> dict:
    """Assemble a schema-shaped suspended result without claiming route validation."""
    _check_input_content(input_bundle)
    if (assessment.status != "DETERMINED" or
            assessment.residual_purchase_sensitivity is None or
            assessment.unit != "tonne"):
        raise ValueError("determined tonne exposure required")
    if adverse_price_direction not in {"UP", "DOWN", "TWO_SIDED", "CONDITIONAL"}:
        raise ValueError("invalid adverse price direction")
    if not isinstance(reason, str) or not reason:
        raise ValueError("explicit suspension reason required")
    groups = input_bundle.get("exposure_inputs", [])
    if len(groups) != 1:
        raise ValueError("one exposure input group required")
    group = groups[0]
    terms = {term["term_id"]: term for term in input_bundle["terms_catalog"]}
    if proposed_term_id not in terms:
        raise ValueError("proposed term missing")
    term = terms[proposed_term_id]
    catalogs = load_gate_catalogs()
    if term["product_code"] not in catalogs.products:
        raise ValueError("product code missing from catalog")
    if model_proposal is not None:
        if not isinstance(model_proposal, Mapping):
            raise ValueError("model proposal must be a mapping")
        model_gate = validate_model_proposal(model_proposal, term["product_code"], catalogs)
        if reason == "ROUTE_PLANNED" and "ROUTE_NOT_ENABLED" not in model_gate.codes:
            raise ValueError("claimed planned route is not confirmed by model gate")
        model_proposals = [deepcopy(dict(model_proposal))]
        rejection_reasons = list(dict.fromkeys([reason, *model_gate.codes]))
    else:
        model_proposals = []
        rejection_reasons = [reason]
    exposure_id = "DERIVED_" + group["exposure_input_id"]
    proposal_id = "PROPOSAL_" + proposed_term_id
    field = deepcopy(group["business_legs"][0]["fields"]["quantity_schedule"])
    field.update({
        "value": assessment.residual_purchase_sensitivity,
        "value_type": "NUMBER", "unit": "tonne", "currency": None,
        "verification_method": "DERIVATIVE_AFFINE_SENSITIVITY_V1",
        "verification_status": "CHECKED",
    })
    exposure_fields = deepcopy(group["fields"])
    exposure_fields["net_price_sensitive_quantity"] = field
    exposure_fields["price_basis"] = deepcopy(group["business_legs"][0]["fields"]["basis_adjustment"])
    exposure = {
        "exposure_id": exposure_id,
        "exposure_input_ids": [group["exposure_input_id"]],
        "risk_path_id": group["risk_path_id"],
        "commodity_id": group["commodity_id"],
        "adverse_price_direction": adverse_price_direction,
        "business_legs": deepcopy(group["business_legs"]),
        "existing_protections": deepcopy(group["existing_protections"]),
        "fields": exposure_fields,
    }
    check_id = "ROUTE_STATUS_" + proposed_term_id
    return {
        "kind": "DerivativesBundle", "schema_version": "2.0",
        "bundle_id": "SUSPENDED_" + input_bundle["bundle_id"],
        "task_id": input_bundle["task_id"],
        "company_id": input_bundle["company_id"],
        "as_of": input_bundle["as_of"],
        "generation_id": input_bundle["generation_id"],
        "input_version": input_bundle["input_version"],
        "input_hash": input_bundle["input_hash"],
        "producer_node": "DERIVATIVE",
        "reference_ids": sorted(set(input_bundle["reference_ids"]) |
                                {group["exposure_input_id"], proposed_term_id}),
        "case_bundle_id": input_bundle["case_bundle_id"],
        "input_bundle_id": input_bundle["bundle_id"],
        "applicability_rules_version": catalogs.route_version,
        "contract_rules_version": catalogs.contract_version,
        "exposure_assessments": [{
            "assessment_id": "ASSESSMENT_" + group["exposure_input_id"],
            "exposure_input_id": group["exposure_input_id"],
            "risk_path_id": group["risk_path_id"],
            "status": "DETERMINED", "exposure_ids": [exposure_id],
            "reason": "Affine business and existing protection sensitivity determined",
            "data_gap_paths": [],
        }],
        "exposures": [exposure],
        "proposals": [{
            "proposal_id": proposal_id, "exposure_id": exposure_id,
            "product_code": term["product_code"],
            "strategy_term_id": None, "term_ids": [proposed_term_id],
            "suitability_reason": "Synthetic calculation candidate only",
            "branch_status": "VALUATION_SUSPENDED",
            "rejection_reasons": rejection_reasons,
            "model_proposals": model_proposals,
        }],
        "contract_drafts": [],
        "recommendations": [{
            "exposure_id": exposure_id, "branch_status": "VALUATION_SUSPENDED",
            "selected_contract_draft_ids": [], "model_run_ids": [],
            "analysis_result_ids": [], "reason": reason, "rank_trace": [],
        }],
        "model_runs": [], "analysis_results": [],
        "validation_records": [{
            "validation_record_id": check_id,
            "check_id": "PRODUCT_ROUTE_ENABLEMENT",
            "status": "GAP", "target_id": proposed_term_id,
            "method_version": catalogs.route_version,
            "reason": ",".join(rejection_reasons),
        }],
        "supplement_requests": [], "data_gaps": [],
    }


def prepare_input_gap_bundle(
    input_bundle: Mapping, assessment: AffineExposure, *,
    needs: tuple[DataNeed, ...],
) -> dict:
    """Return an empty-calculation v2 output bound to exact missing fields."""
    _check_input_content(input_bundle)
    if assessment.status != "INPUT_GAP" or not assessment.issues:
        raise ValueError("input-gap assessment required")
    groups = input_bundle.get("exposure_inputs", [])
    if len(groups) != 1:
        raise ValueError("one exposure input group required")
    group = groups[0]
    if (not isinstance(needs, tuple) or not needs or
            any(not isinstance(need, DataNeed) or
                need.exposure_input_id != group["exposure_input_id"] or
                need.risk_path_id != group["risk_path_id"] or
                not any(need.field_path.split(".")[-1] in issue
                        for issue in assessment.issues)
                for need in needs)):
        raise ValueError("needs must locate actual assessed input gaps")
    identity = InputIdentity(*(
        input_bundle[name] for name in (
            "bundle_id", "task_id", "company_id", "case_bundle_id",
            "as_of", "generation_id", "input_version", "input_hash")))
    requests = list(build_supplement_requests(identity, needs))
    gaps = [{key: value for key, value in request.items() if key != "request_id"}
            for request in requests]
    catalogs = load_gate_catalogs()
    return {
        "kind": "DerivativesBundle", "schema_version": "2.0",
        "bundle_id": "GAP_" + input_bundle["bundle_id"],
        "task_id": input_bundle["task_id"],
        "company_id": input_bundle["company_id"],
        "as_of": input_bundle["as_of"],
        "generation_id": input_bundle["generation_id"],
        "input_version": input_bundle["input_version"],
        "input_hash": input_bundle["input_hash"],
        "producer_node": "DERIVATIVE",
        "reference_ids": sorted(set(input_bundle["reference_ids"]) |
                                {group["exposure_input_id"]}),
        "case_bundle_id": input_bundle["case_bundle_id"],
        "input_bundle_id": input_bundle["bundle_id"],
        "applicability_rules_version": catalogs.route_version,
        "contract_rules_version": catalogs.contract_version,
        "exposure_assessments": [{
            "assessment_id": "ASSESSMENT_" + group["exposure_input_id"],
            "exposure_input_id": group["exposure_input_id"],
            "risk_path_id": group["risk_path_id"],
            "status": "INPUT_GAP", "exposure_ids": [],
            "reason": ",".join(assessment.issues),
            "data_gap_paths": [need.field_path for need in needs],
        }],
        "exposures": [], "proposals": [], "contract_drafts": [],
        "recommendations": [], "model_runs": [], "analysis_results": [],
        "validation_records": [{
            "validation_record_id": "EXPOSURE_GAP_" + group["exposure_input_id"],
            "check_id": "AFFINE_EXPOSURE_INPUT_COMPLETENESS",
            "status": "GAP", "target_id": group["exposure_input_id"],
            "method_version": "AFFINE_EXPOSURE_V1",
            "reason": ",".join(assessment.issues),
        }],
        "supplement_requests": requests, "data_gaps": gaps,
    }
