"""Deterministic companion checks for the opt-in M1 contract patch."""

from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path

from .gates import GateDecision, GateIssue
from .schema_validation import load_bundle_schema, validate_schema


M1_SCHEMA_DIR = Path(__file__).resolve().parents[3] / "docs" / "d0" / "m1-patch"
DETAILED_LEG_FIELDS = frozenset({
    "quantity_schedule", "price_formula", "fixing_schedule", "delivery_schedule", "payment_schedule",
    "commodity_specification", "currency", "fixed_price_portion", "price_pass_through_rule",
    "execution_status", "basis_adjustment",
})


def canonical_hash(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                         separators=(",", ":")).encode("utf-8")
    return sha256(payload).hexdigest()


def content_hash(bundle: dict) -> str:
    """Hash stable fields. Effective timestamps are part of the content."""
    stable = {key: value for key, value in bundle.items()
              if key not in {"content_hash", "generated_at"}}
    return canonical_hash(stable)


def _pointer(document, path):
    for encoded in path.split("/")[1:]:
        token = encoded.replace("~1", "/").replace("~0", "~")
        if isinstance(document, list):
            if not token.isascii() or not token.isdecimal() or (len(token) > 1 and token[0] == "0"):
                raise KeyError(token)
            document = document[int(token)]
        else:
            document = document[token]
    return document


def _escaped(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


def validate_business_data_statement(bundle: dict) -> GateDecision:
    issues = []
    unknown_paths, granularities = set(), set()
    gap_paths = {gap["field_path"] for gap in bundle["data_gaps"]}
    for group_index, group in enumerate(bundle["exposure_inputs"]):
        base_path = f"/exposure_inputs/{group_index}/business_legs"
        if not group["business_legs"] and base_path not in gap_paths:
            issues.append(GateIssue("BUSINESS_LEGS_GAP_MISSING", base_path))
        for leg_index, leg in enumerate(group["business_legs"]):
            granularities.add(leg["leg_granularity"])
            fields = leg["fields"]
            unknown_fields = {name for name, field in fields.items() if field["field_status"] == "UNKNOWN"}
            if leg["leg_granularity"] == "SUMMARY":
                unknown_fields.update(DETAILED_LEG_FIELDS - fields.keys())
            unknown_paths.update(f"{base_path}/{leg_index}/fields/{_escaped(name)}" for name in unknown_fields)
    if len(granularities) == 1:
        granularity, = granularities
    else:
        granularity = "MIXED" if granularities else "UNAVAILABLE"
    statement = bundle["business_data_statement"]
    if statement["granularity"] != granularity:
        issues.append(GateIssue("BUSINESS_DATA_GRANULARITY_MISMATCH", "business_data_statement.granularity"))
    if set(statement["unknown_field_paths"]) != unknown_paths:
        issues.append(GateIssue("BUSINESS_UNKNOWN_PATHS_MISMATCH", "business_data_statement.unknown_field_paths"))
    for path in sorted(unknown_paths - gap_paths):
        issues.append(GateIssue("BUSINESS_FIELD_GAP_MISSING", path))
    return GateDecision(tuple(issues))


def validate_scenario_decisions(decisions: list[dict]) -> GateDecision:
    issues, checked_inputs, checked_scenarios = [], set(), set()
    for index, decision in enumerate(decisions):
        path = f"scenario_status_decision.{index}"
        identity = (decision["snapshot_id"], decision["inputs_checked_hash"])
        scenario_snapshot = (decision["scenario_id"], decision["snapshot_id"])
        if identity in checked_inputs or scenario_snapshot in checked_scenarios:
            issues.append(GateIssue("DUPLICATE_SCENARIO_DECISION", path))
        checked_inputs.add(identity)
        checked_scenarios.add(scenario_snapshot)
        if canonical_hash(decision["inputs_checked"]) != decision["inputs_checked_hash"]:
            issues.append(GateIssue("SCENARIO_INPUTS_HASH_MISMATCH", path))
        market_snapshots = {item["snapshot_id"] for item in decision["inputs_checked"] if item["role"] == "MARKET_SNAPSHOT"}
        if market_snapshots and decision["snapshot_id"] not in market_snapshots:
            issues.append(GateIssue("SCENARIO_SNAPSHOT_MISMATCH", path))
        decided_at = datetime.fromisoformat(decision["decided_at"])
        for ref_index, item in enumerate(decision["inputs_checked"]):
            available_at = item["available_at"]
            observed_at = item["observed_at"]
            if available_at is not None and (datetime.fromisoformat(available_at) > decided_at or
                    (observed_at is not None and datetime.fromisoformat(observed_at) > datetime.fromisoformat(available_at))):
                issues.append(GateIssue("SCENARIO_INPUT_NOT_AVAILABLE", f"{path}.inputs_checked.{ref_index}"))
    return GateDecision(tuple(issues))


def validate_model_market_refs(bundle: dict, upstream: dict) -> GateDecision:
    """Resolve each declared report field through the exact checked ModelRun reference."""
    issues = []
    sources = {source["source_record_id"]: source for source in upstream["source_refs"]}
    permissions = {rule["permission_id"]: rule for rule in upstream["permission_records"]}
    for index, anchor in enumerate(bundle["report_market_refs"]):
        issue_path = f"report_market_refs.{index}"
        runs = [run for run in bundle["model_runs"] if run["model_run_id"] == anchor["model_run_id"]]
        if (anchor["anchor_type"] != "MODEL_RUN" or len(runs) != 1 or
                runs[0]["input_hash"] != bundle["input_hash"] or
                runs[0]["validation_status"] != "CHECKED" or runs[0]["applicability_status"] != "CHECKED"):
            issues.append(GateIssue("REPORT_MARKET_MODEL_UNVERIFIED", issue_path))
            continue
        declared_refs = [ref for ref in runs[0]["input_refs"] if
                         ref["role"] == "MARKET_SNAPSHOT" and ref.get("snapshot_id") == anchor["snapshot_id"] and
                         ref["field_path"] == anchor["field_path"] and ref["bundle_id"] == upstream["bundle_id"] and
                         ref["bundle_version"] == upstream["schema_version"] and ref["verification_status"] == "CHECKED"]
        snapshots = [snap for snap in upstream["market_snapshots"] if snap["market_snapshot_id"] == anchor["snapshot_id"]]
        primary = [snap for snap in upstream["market_snapshots"]
                   if snap["market_snapshot_id"] == runs[0]["market_snapshot_id"]]
        if len(declared_refs) != 1 or len(snapshots) != 1 or len(primary) != 1:
            issues.append(GateIssue("REPORT_MARKET_FIELD_NOT_COVERED", issue_path))
            continue
        try:
            resolved = _pointer(snapshots[0], anchor["field_path"])
        except (KeyError, IndexError, TypeError, ValueError):
            resolved = None
        if (not isinstance(resolved, dict) or resolved.get("field_status") not in
                {"PUBLIC_CORROBORATED", "USER_PROVIDED_UNCORROBORATED"} or
                resolved.get("verification_status") != "CHECKED" or resolved.get("value") is None):
            issues.append(GateIssue("REPORT_MARKET_FIELD_UNAVAILABLE", issue_path))
            continue
        ref, = declared_refs
        permission = permissions.get(resolved["permission_ref"], {})
        source = sources.get(resolved["source_ref"], {})
        if (any(ref[key] != resolved[key] for key in ("source_ref", "unit", "observed_at")) or
                permission.get("report_display") != "ALLOWED" or source.get("permission_ref") != resolved["permission_ref"]):
            issues.append(GateIssue("REPORT_MARKET_FIELD_PROVENANCE_MISMATCH", issue_path))
    return GateDecision(tuple(issues))


def validate_m1_bundle(bundle: dict, upstream: dict | None = None) -> GateDecision:
    """Validate the versioned artifact without changing existing v2.0 entry points."""
    schema = load_bundle_schema(M1_SCHEMA_DIR)
    kind = bundle.get("kind")
    rule = {"$ref": f"#/$defs/{kind}"} if kind in ("DerivativeInputBundle", "DerivativesBundle") else None
    shape = validate_schema(bundle, schema, subschema=rule)
    if not shape.accepted:
        return shape
    if content_hash(bundle) != bundle["content_hash"]:
        return GateDecision((GateIssue("CONTENT_HASH_MISMATCH", "content_hash"),))
    if bundle["kind"] == "DerivativeInputBundle":
        return validate_business_data_statement(bundle)

    issues = list(validate_scenario_decisions(bundle["scenario_status_decision"]).issues)
    conflicts = {}
    for assessment in bundle["exposure_assessments"]:
        if assessment["status"] != "DIRECTION_CONFLICT":
            continue
        details = assessment["conflict_details"]
        assessment_id = assessment["assessment_id"]
        conflicts[assessment_id] = assessment
        package_versions = {entry["bundle_id"]: entry["schema_version"] for entry in details["bundles"]}
        if ({bundle["case_bundle_id"], bundle["bundle_id"]} != package_versions.keys() or
                package_versions.get(bundle["bundle_id"]) != bundle["schema_version"] or
                any(details["lineage"][key] != bundle[key] for key in ("generation_id", "input_hash"))):
            issues.append(GateIssue("CONFLICT_LINEAGE_MISMATCH", assessment_id))
    for index, ref in enumerate(bundle["cross_package_outcome_refs"]):
        if ref["assessment_id"] not in conflicts:
            issues.append(GateIssue("CONFLICT_ASSESSMENT_REF_MISSING", f"cross_package_outcome_refs.{index}"))
    if upstream is not None:
        upstream_decision = validate_schema(upstream, schema, subschema={"$ref": "#/$defs/DerivativeInputBundle"})
        if not upstream_decision.accepted:
            return upstream_decision
        if (content_hash(upstream) != upstream["content_hash"] or bundle["input_bundle_id"] != upstream["bundle_id"] or
                any(bundle[key] != upstream[key] for key in ("task_id", "company_id", "generation_id", "as_of",
                                                           "input_version", "input_hash", "case_bundle_id"))):
            issues.append(GateIssue("UPSTREAM_BUNDLE_MISMATCH", "input_bundle_id"))
        else:
            issues.extend(validate_business_data_statement(upstream).issues)
            issues.extend(validate_model_market_refs(bundle, upstream).issues)
            lookup = {group["exposure_input_id"]: group for group in upstream["exposure_inputs"]}
            evidence_ids = set(upstream["reference_ids"]) | set(bundle["reference_ids"])
            for assessment_id, assessment in conflicts.items():
                group = lookup.get(assessment["exposure_input_id"], {})
                details = assessment["conflict_details"]
                leg_ids = {leg["leg_id"] for leg in group.get("business_legs", [])}
                if (assessment["risk_path_id"] != group.get("risk_path_id") or
                        not {entry["leg_id"] for entry in details["affected_legs"]} <= leg_ids or
                        not {entry["reference_id"] for entry in details["evidence_refs"]} <= evidence_ids):
                    issues.append(GateIssue("CONFLICT_EVIDENCE_UNRESOLVED", assessment_id))
    elif bundle["report_market_refs"]:
        issues.append(GateIssue("REPORT_MARKET_INPUT_BUNDLE_MISSING", "report_market_refs"))
    return GateDecision(tuple(issues))
