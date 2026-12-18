"""Deterministic, versioned requests for missing RiskCase inputs."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from .gates import GateCatalogs, GateDecision, GateIssue
from .input_acceptance import InputIdentity, check_input_identity


@dataclass(frozen=True)
class DataNeed:
    field_path: str
    reason: str
    blocked_calculation: str
    required_permission: str
    expected_period: str
    expected_unit: str | None
    exposure_id: str | None = None
    exposure_input_id: str | None = None
    risk_path_id: str | None = None
    term_id: str | None = None
    feature_id: str | None = None
    source_attempts: tuple[str, ...] = ()


@dataclass(frozen=True)
class CatalogRequiredFields:
    term_fields: tuple[str, ...]
    market_fields: tuple[str, ...]
    seasoned_fields: tuple[str, ...]


def required_catalog_fields(
        product_code: str, catalogs: GateCatalogs) -> CatalogRequiredFields:
    """Expose the static minimum names; do not assert data readiness."""
    if not isinstance(catalogs, GateCatalogs):
        raise ValueError("catalogs are required")
    product = catalogs.products.get(product_code) if isinstance(product_code, str) else None
    if not isinstance(product, dict):
        raise ValueError("unknown product code")
    groups = []
    for values in (
            (*catalogs.required_term_fields, *product.get("required_term_fields", ())),
            product.get("required_market_fields"),
            product.get("required_seasoned_fields")):
        if (not isinstance(values, (tuple, list)) or
                any(not _id(item) for item in values)):
            raise ValueError("catalog contains invalid requirement names")
        groups.append(tuple(dict.fromkeys(values)))
    return CatalogRequiredFields(*groups)


def _id(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def build_supplement_requests(
    base: InputIdentity, needs: tuple[DataNeed, ...],
) -> tuple[dict, ...]:
    """Bind each exact gap to one immutable base input generation."""
    if not check_input_identity(base).accepted:
        raise ValueError("base input identity is invalid")
    if not isinstance(needs, (tuple, list)) or not needs:
        raise ValueError("at least one data need is required")
    seen = set()
    requests = []
    for need in needs:
        if not isinstance(need, DataNeed):
            raise ValueError("each need must be a DataNeed")
        if any(not _id(value) for value in (
                need.field_path, need.reason, need.blocked_calculation,
                need.required_permission, need.expected_period)):
            raise ValueError("need must name field, reason, use and period")
        if need.required_permission not in (
                "internal_calculation", "model_transfer", "report_display", "export"):
            raise ValueError("unknown permission purpose")
        if need.expected_unit is not None and not _id(need.expected_unit):
            raise ValueError("expected unit must be nonempty when specified")
        if (not _id(need.exposure_id) and not _id(need.term_id) and
                not (_id(need.exposure_input_id) and _id(need.risk_path_id))):
            raise ValueError("need requires an exposure, term or raw risk locator")
        if need.exposure_input_id is not None and not _id(need.risk_path_id):
            raise ValueError("raw exposure locator needs risk_path_id")
        if (not isinstance(need.source_attempts, tuple) or
                any(not _id(item) for item in need.source_attempts)):
            raise ValueError("source attempts must be identified")
        identity = (need.exposure_id, need.exposure_input_id,
                    need.risk_path_id, need.term_id, need.feature_id,
                    need.field_path, need.required_permission)
        if identity in seen:
            raise ValueError("duplicate data need")
        seen.add(identity)
        digest = hashlib.sha256(json.dumps(
            (base.generation_id, base.input_hash, identity),
            ensure_ascii=False, separators=(",", ":"),
        ).encode("utf-8")).hexdigest()[:24]
        requests.append({
            "request_id": "supplement-" + digest,
            "field_path": need.field_path,
            "exposure_id": need.exposure_id,
            "exposure_input_id": need.exposure_input_id,
            "risk_path_id": need.risk_path_id,
            "term_id": need.term_id,
            "feature_id": need.feature_id,
            "reason": need.reason,
            "blocked_calculation": need.blocked_calculation,
            "expected_unit": need.expected_unit,
            "expected_period": need.expected_period,
            "required_permission": need.required_permission,
            "base_generation_id": base.generation_id,
            "base_input_hash": base.input_hash,
            "source_attempts": list(need.source_attempts),
        })
    return tuple(requests)


def check_replacement_generation(
    base: InputIdentity, replacement: InputIdentity,
) -> GateDecision:
    """Reject silent overwrite or a cross-task/company supplement."""
    issues = list(check_input_identity(base).issues)
    issues.extend(check_input_identity(replacement).issues)
    if issues:
        return GateDecision(tuple(issues))
    if base.task_id != replacement.task_id or base.company_id != replacement.company_id:
        issues.append(GateIssue("CROSS_TASK_SUPPLEMENT", "task_id/company_id"))
    if replacement.generation_id == base.generation_id:
        issues.append(GateIssue("STALE_GENERATION", "generation_id"))
    if replacement.input_version <= base.input_version:
        issues.append(GateIssue("INPUT_VERSION_NOT_ADVANCED", "input_version"))
    if replacement.input_hash == base.input_hash:
        issues.append(GateIssue("INPUT_HASH_NOT_CHANGED", "input_hash"))
    return GateDecision(tuple(issues))
