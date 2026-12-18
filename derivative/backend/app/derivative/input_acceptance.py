"""Fail-closed metadata checks before reading RiskCase facts.

These checks do not replace the v2 JSON Schema or prove business accuracy.
They can run before a complete authorized RiskCase bundle is available.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime

from .gates import GateDecision, GateIssue


@dataclass(frozen=True)
class InputIdentity:
    bundle_id: str
    task_id: str
    company_id: str
    case_bundle_id: str
    as_of: str
    generation_id: str
    input_version: int
    input_hash: str


def _instant(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None and parsed.utcoffset() is not None else None


def _finite(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


def check_input_identity(
    identity: InputIdentity, *, expected_generation_id: str | None = None,
    expected_input_hash: str | None = None,
) -> GateDecision:
    """Check envelope atoms and reject stale generation references."""
    issues = []
    if not isinstance(identity, InputIdentity):
        return GateDecision((GateIssue("INPUT_IDENTITY_INVALID", "identity"),))
    for name in ("bundle_id", "task_id", "company_id", "case_bundle_id",
                 "generation_id"):
        if not isinstance(getattr(identity, name), str) or not getattr(identity, name):
            issues.append(GateIssue("INPUT_IDENTITY_INVALID", name))
    if _instant(identity.as_of) is None:
        issues.append(GateIssue("INPUT_IDENTITY_INVALID", "as_of"))
    if type(identity.input_version) is not int or identity.input_version < 1:
        issues.append(GateIssue("INPUT_IDENTITY_INVALID", "input_version"))
    if (not isinstance(identity.input_hash, str) or
            re.fullmatch(r"[0-9a-f]{64}", identity.input_hash) is None):
        issues.append(GateIssue("INPUT_IDENTITY_INVALID", "input_hash"))
    if (expected_generation_id is not None and
            identity.generation_id != expected_generation_id):
        issues.append(GateIssue("STALE_GENERATION", "generation_id"))
    if expected_input_hash is not None and identity.input_hash != expected_input_hash:
        issues.append(GateIssue("INPUT_HASH_MISMATCH", "input_hash"))
    return GateDecision(tuple(issues))


def check_field_claim(
    claim: Mapping, sources: Mapping[str, Mapping],
    permissions: Mapping[str, Mapping], as_of: str, *,
    use: str = "internal_calculation",
) -> GateDecision:
    """Validate one field's value, provenance, permission and time cutoff."""
    if (not isinstance(claim, Mapping) or not isinstance(sources, Mapping) or
            not isinstance(permissions, Mapping)):
        return GateDecision((GateIssue("FIELD_INVALID", "field"),))
    cutoff = _instant(as_of)
    if cutoff is None:
        return GateDecision((GateIssue("INPUT_IDENTITY_INVALID", "as_of"),))
    issues = []
    status = claim.get("field_status")
    value = claim.get("value")
    if status in ("UNKNOWN", "NOT_APPLICABLE"):
        if value is not None:
            issues.append(GateIssue("UNKNOWN_VALUE_PRESENT", "value"))
        if status == "NOT_APPLICABLE" and not claim.get("verification_method"):
            issues.append(GateIssue("NOT_APPLICABLE_UNJUSTIFIED", "verification_method"))
        return GateDecision(tuple(issues))
    if status not in ("PUBLIC_CORROBORATED", "USER_PROVIDED_UNCORROBORATED"):
        return GateDecision((GateIssue("FIELD_INVALID", "field_status"),))
    if claim.get("verification_status") != "CHECKED":
        issues.append(GateIssue("FIELD_NOT_CHECKED", "verification_status"))
    if not isinstance(claim.get("verification_method"), str) or not claim["verification_method"]:
        issues.append(GateIssue("FIELD_INVALID", "verification_method"))
    value_type = claim.get("value_type")
    if value_type == "NUMBER":
        if not _finite(value):
            issues.append(GateIssue("FIELD_INVALID", "value"))
    elif value_type == "STRING":
        if not isinstance(value, str) or not value:
            issues.append(GateIssue("FIELD_INVALID", "value"))
    elif value_type == "BOOLEAN":
        if type(value) is not bool:
            issues.append(GateIssue("FIELD_INVALID", "value"))
    elif value_type == "OBJECT":
        if not isinstance(value, Mapping):
            issues.append(GateIssue("FIELD_INVALID", "value"))
    elif value_type == "ARRAY":
        if not isinstance(value, list):
            issues.append(GateIssue("FIELD_INVALID", "value"))
    elif value_type == "DATE":
        try:
            if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
                raise ValueError
        except ValueError:
            issues.append(GateIssue("FIELD_INVALID", "value"))
    elif value_type == "DATETIME":
        if _instant(value) is None:
            issues.append(GateIssue("FIELD_INVALID", "value"))
    else:
        issues.append(GateIssue("FIELD_INVALID", "value_type"))
    observed = _instant(claim.get("observed_at"))
    if observed is None or observed > cutoff:
        issues.append(GateIssue("LOOKAHEAD_FIELD", "observed_at"))
    valid_from = _instant(claim.get("valid_from")) if claim.get("valid_from") is not None else None
    valid_to = _instant(claim.get("valid_to")) if claim.get("valid_to") is not None else None
    if ((claim.get("valid_from") is not None and valid_from is None) or
            (claim.get("valid_to") is not None and valid_to is None) or
            (valid_from is not None and valid_to is not None and valid_from > valid_to)):
        issues.append(GateIssue("FIELD_VALIDITY_INVALID", "valid_from/valid_to"))
    source_id = claim.get("source_ref")
    permission_id = claim.get("permission_ref")
    source = sources.get(source_id) if isinstance(source_id, str) else None
    permission = permissions.get(permission_id) if isinstance(permission_id, str) else None
    if not isinstance(source, Mapping) or source.get("permission_ref") != permission_id:
        issues.append(GateIssue("SOURCE_REFERENCE_INVALID", "source_ref"))
    if isinstance(source, Mapping):
        for timestamp in ("obtained_at", "published_at"):
            if source.get(timestamp) is not None:
                source_time = _instant(source[timestamp])
                if source_time is None or source_time > cutoff:
                    issues.append(GateIssue("LOOKAHEAD_SOURCE", timestamp))
    if not isinstance(permission, Mapping) or permission.get(use) != "ALLOWED":
        issues.append(GateIssue("SOURCE_PERMISSION_GAP", "permission_ref"))
    return GateDecision(tuple(issues))


def check_typed_claim(
        field_name: str, claim: Mapping, sources: Mapping[str, Mapping],
        permissions: Mapping[str, Mapping], as_of: str, *,
        use: str = "internal_calculation") -> GateDecision:
    """Add known high-risk OBJECT shapes to the provenance gate."""
    from .value_shapes import SUPPORTED_OBJECT_FIELDS, check_object_value

    issues = list(check_field_claim(claim, sources, permissions, as_of,
                                    use=use).issues)
    if (field_name in SUPPORTED_OBJECT_FIELDS and isinstance(claim, Mapping) and
            claim.get("field_status") not in ("UNKNOWN", "NOT_APPLICABLE")):
        if claim.get("value_type") != "OBJECT":
            issues.append(GateIssue("OBJECT_SHAPE_INVALID", field_name + ".value_type"))
        else:
            issues.extend(check_object_value(field_name, claim.get("value")).issues)
    return GateDecision(tuple(issues))


def _entries(bundle: Mapping, name: str, issues: list[GateIssue]) -> list[Mapping]:
    value = bundle.get(name)
    if not isinstance(value, list):
        issues.append(GateIssue("INPUT_STRUCTURE_INVALID", name))
        return []
    result = []
    for index, item in enumerate(value):
        if not isinstance(item, Mapping):
            issues.append(GateIssue("INPUT_STRUCTURE_INVALID", f"{name}.{index}"))
        else:
            result.append(item)
    return result


def _index(records: list[Mapping], key: str, path: str,
           issues: list[GateIssue]) -> dict[str, Mapping]:
    indexed = {}
    for index, record in enumerate(records):
        value = record.get(key)
        if not isinstance(value, str) or not value:
            issues.append(GateIssue("INPUT_STRUCTURE_INVALID", f"{path}.{index}.{key}"))
        elif value in indexed:
            issues.append(GateIssue("DUPLICATE_REFERENCE", f"{path}.{index}.{key}"))
        else:
            indexed[value] = record
    return indexed


def _claims(bundle: Mapping, issues: list[GateIssue]):
    """Yield known v2 claim locations; this is not JSON Schema validation."""
    for index, item in enumerate(_entries(bundle, "exposure_inputs", issues)):
        yield f"exposure_inputs.{index}.fields", item.get("fields")
        legs = item.get("business_legs")
        if not isinstance(legs, list):
            issues.append(GateIssue("INPUT_STRUCTURE_INVALID",
                                    f"exposure_inputs.{index}.business_legs"))
            continue
        for leg_index, leg in enumerate(legs):
            yield (f"exposure_inputs.{index}.business_legs.{leg_index}.fields",
                   leg.get("fields") if isinstance(leg, Mapping) else None)
    for index, term in enumerate(_entries(bundle, "terms_catalog", issues)):
        yield f"terms_catalog.{index}.fields", term.get("fields")
        if term.get("seasoned_state") is not None:
            yield f"terms_catalog.{index}.seasoned_state", term.get("seasoned_state")
    for index, snapshot in enumerate(_entries(bundle, "market_snapshots", issues)):
        quotes = snapshot.get("quotes")
        if not isinstance(quotes, list):
            issues.append(GateIssue("INPUT_STRUCTURE_INVALID",
                                    f"market_snapshots.{index}.quotes"))
            continue
        for quote_index, quote in enumerate(quotes):
            yield (f"market_snapshots.{index}.quotes.{quote_index}.fields",
                   quote.get("fields") if isinstance(quote, Mapping) else None)
    for index, history in enumerate(_entries(bundle, "history_sets", issues)):
        observations = history.get("observations")
        if not isinstance(observations, list):
            issues.append(GateIssue("INPUT_STRUCTURE_INVALID",
                                    f"history_sets.{index}.observations"))
            continue
        for observation_index, observation in enumerate(observations):
            yield (f"history_sets.{index}.observations.{observation_index}.value",
                   {"value": observation.get("value")}
                   if isinstance(observation, Mapping) else None)
    for index, boundary in enumerate(_entries(bundle, "stress_boundaries", issues)):
        yield f"stress_boundaries.{index}", boundary
    yield "enterprise_constraints", bundle.get("enterprise_constraints")
    for index, context in enumerate(_entries(bundle, "contracting_contexts", issues)):
        yield f"contracting_contexts.{index}.fields", context.get("fields")


def check_input_bundle_metadata(
        bundle: Mapping, *, expected_generation_id: str | None = None,
        expected_input_hash: str | None = None) -> GateDecision:
    """Check v2 input identity, provenance, rights and publication cutoff.

    This is a semantic metadata gate. A separate Draft 2020-12 JSON Schema
    validator is still required for complete shape and value validation.
    """
    if not isinstance(bundle, Mapping):
        return GateDecision((GateIssue("INPUT_STRUCTURE_INVALID", "bundle"),))
    issues: list[GateIssue] = []
    if (bundle.get("kind") != "DerivativeInputBundle" or
            bundle.get("producer_node") != "RISKCASE" or
            bundle.get("schema_version") != "2.0"):
        issues.append(GateIssue("INPUT_STRUCTURE_INVALID", "kind/producer_node/schema_version"))
    identity = InputIdentity(*(bundle.get(key) for key in (
        "bundle_id", "task_id", "company_id", "case_bundle_id", "as_of",
        "generation_id", "input_version", "input_hash")))
    issues.extend(check_input_identity(
        identity, expected_generation_id=expected_generation_id,
        expected_input_hash=expected_input_hash).issues)
    cutoff = _instant(bundle.get("as_of"))
    references = bundle.get("reference_ids")
    if (not isinstance(references, list) or
            any(not isinstance(ref, str) or not ref for ref in references) or
            len(references) != len(set(ref for ref in references if isinstance(ref, str)))):
        issues.append(GateIssue("INPUT_STRUCTURE_INVALID", "reference_ids"))
    source_records = _entries(bundle, "source_refs", issues)
    permission_records = _entries(bundle, "permission_records", issues)
    sources = _index(source_records, "source_record_id", "source_refs", issues)
    permissions = _index(permission_records, "permission_id", "permission_records", issues)
    rights = ("acquire", "retain", "internal_calculation", "model_transfer",
              "report_display", "export")
    for index, permission in enumerate(permission_records):
        for right in rights:
            if permission.get(right) not in (
                    "ALLOWED", "DENIED", "UNKNOWN", "NOT_APPLICABLE"):
                issues.append(GateIssue("INPUT_STRUCTURE_INVALID",
                                        f"permission_records.{index}.{right}"))
    for index, source in enumerate(source_records):
        path = f"source_refs.{index}"
        permission_ref = source.get("permission_ref")
        permission = permissions.get(permission_ref) if isinstance(permission_ref, str) else None
        if (permission is None or permission.get("acquire") != "ALLOWED" or
                permission.get("retain") != "ALLOWED"):
            issues.append(GateIssue("SOURCE_PERMISSION_GAP", path + ".permission_ref"))
        if not all(isinstance(source.get(key), str) and source[key]
                   for key in ("source_id", "version", "location")):
            issues.append(GateIssue("INPUT_STRUCTURE_INVALID", path))
        for key in ("obtained_at", "published_at"):
            value = source.get(key)
            if key == "published_at" and value is None:
                continue
            instant = _instant(value)
            if instant is None or cutoff is None or instant > cutoff:
                issues.append(GateIssue("LOOKAHEAD_SOURCE", path + "." + key))
    if cutoff is None:
        return GateDecision(tuple(issues))
    for section in ("terms_catalog", "history_sets"):
        for index, record in enumerate(_entries(bundle, section, issues)):
            source_id, permission_id = record.get("source_ref"), record.get("permission_ref")
            source = sources.get(source_id) if isinstance(source_id, str) else None
            permission = permissions.get(permission_id) if isinstance(permission_id, str) else None
            if (not isinstance(source, Mapping) or
                    source.get("permission_ref") != permission_id or
                    not isinstance(permission, Mapping) or
                    permission.get("internal_calculation") != "ALLOWED"):
                issues.append(GateIssue("SOURCE_PERMISSION_GAP",
                                        f"{section}.{index}.source_ref"))
    for index, snapshot in enumerate(_entries(bundle, "market_snapshots", issues)):
        observed = _instant(snapshot.get("observed_at"))
        if observed is None or observed > cutoff:
            issues.append(GateIssue("LOOKAHEAD_FIELD",
                                    f"market_snapshots.{index}.observed_at"))
    for index, history in enumerate(_entries(bundle, "history_sets", issues)):
        observations = history.get("observations")
        if not isinstance(observations, list):
            continue
        for obs_index, observation in enumerate(observations):
            if not isinstance(observation, Mapping):
                continue
            observed = _instant(observation.get("observed_at"))
            available = _instant(observation.get("available_at"))
            if (observed is None or available is None or
                    observed > available or available > cutoff):
                issues.append(GateIssue(
                    "LOOKAHEAD_FIELD",
                    f"history_sets.{index}.observations.{obs_index}.available_at"))
    for path, group in _claims(bundle, issues):
        if not isinstance(group, Mapping):
            issues.append(GateIssue("INPUT_STRUCTURE_INVALID", path))
            continue
        for name, claim in group.items():
            if not isinstance(name, str) or not name:
                issues.append(GateIssue("INPUT_STRUCTURE_INVALID", path))
                continue
            decision = check_typed_claim(name, claim, sources, permissions,
                                         bundle["as_of"])
            issues.extend(GateIssue(issue.code, f"{path}.{name}.{issue.path}")
                          for issue in decision.issues)
    return GateDecision(tuple(issues))


def accept_input_bundle(
        bundle: Mapping, *, expected_generation_id: str | None = None,
        expected_input_hash: str | None = None) -> GateDecision:
    """Require both the repository v2 shape and semantic metadata checks."""
    from .schema_validation import load_bundle_schema, validate_schema

    shape = validate_schema(
        bundle, load_bundle_schema(),
        subschema={"$ref": "#/$defs/DerivativeInputBundle"})
    if not shape.accepted:
        return shape
    return check_input_bundle_metadata(
        bundle, expected_generation_id=expected_generation_id,
        expected_input_hash=expected_input_hash)
