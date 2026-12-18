"""Fail-closed Derivative gates. This module does not price or create case data."""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Mapping


@dataclass(frozen=True)
class GateIssue:
    code: str
    path: str


@dataclass(frozen=True)
class GateDecision:
    issues: tuple[GateIssue, ...]

    @property
    def accepted(self) -> bool:
        return not self.issues

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(issue.code for issue in self.issues))

    @property
    def missing_paths(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(issue.path for issue in self.issues
                                   if issue.code in {"CONTRACT_INCOMPLETE", "SOURCE_PERMISSION_GAP"}))


@dataclass(frozen=True)
class GateCatalogs:
    products: Mapping[str, dict]
    models: Mapping[str, dict]
    methods: Mapping[str, dict]
    routes: Mapping[str, dict]
    model_version: str
    route_version: str
    contract_version: str
    contract_rules: dict
    required_term_fields: tuple[str, ...]


def _document(name: str, root: Path) -> dict:
    with (root / name).open(encoding="utf-8") as source:
        return json.load(source)


def load_gate_catalogs(root: Path | None = None) -> GateCatalogs:
    """Read repository-owned rules. No external data source is contacted."""
    root = root or Path(__file__).resolve().parents[3] / "docs" / "d0"
    products = _document("commodity-product-matrix.json", root)
    models = _document("commodity-pricing-model-catalog.json", root)
    routes = _document("commodity-model-applicability.json", root)
    contracts = _document("derivative-contract-completeness.json", root)
    return GateCatalogs(
        products={item["product_code"]: item for item in products["products"]},
        models={item["model_id"]: item for item in models["models"]},
        methods={item["method_id"]: item for item in models["numerical_methods"]},
        routes={item["rule_id"]: item for item in routes["routes"]},
        model_version=models["catalog_version"],
        route_version=routes["rules_version"],
        contract_version=contracts["rules_version"],
        contract_rules=contracts,
        required_term_fields=tuple(products["global_required_term_fields"]),
    )


def _record(value: object) -> Mapping:
    return value if isinstance(value, Mapping) else {}


def _id(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def _hash(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _known_value(value: object) -> bool:
    return value is not None and (not isinstance(value, (str, list, dict)) or bool(value))


def _finite_number(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


def _lookup(records: Mapping, key: object) -> object:
    return records.get(key) if _id(key) else None


def _items(record: Mapping, key: str) -> list:
    value = record.get(key)
    return value if isinstance(value, list) else []


def _ids(values: list) -> set[str]:
    return {value for value in values if _id(value)}


def _issue(issues: list[GateIssue], code: str, path: str) -> None:
    issues.append(GateIssue(code, path))


def validate_model_proposal(
    proposal: Mapping,
    product_code: str,
    catalogs: GateCatalogs,
    *,
    condition_checker: Callable[[dict, Mapping], GateDecision] | None = None,
) -> GateDecision:
    """Check catalog membership; a code-owned checker must verify every route condition.

    The checker must receive verified terms and market state through its own closure.
    Untrusted LLM flags or a list of asserted conditions are never accepted here.
    """
    proposal = _record(proposal)
    issues: list[GateIssue] = []
    model_id = proposal.get("pricing_model_id")
    method_id = proposal.get("numerical_method_id")
    route_id = proposal.get("applicability_rule_id")
    product = _lookup(catalogs.products, product_code)
    model = _lookup(catalogs.models, model_id)
    method = _lookup(catalogs.methods, method_id)
    route = _lookup(catalogs.routes, route_id)
    if product is None:
        _issue(issues, "UNSUPPORTED_FEATURE_COMBINATION", "product_code")
    if model is None:
        _issue(issues, "UNKNOWN_MODEL_OR_METHOD", "pricing_model_id")
    if method is None:
        _issue(issues, "UNKNOWN_MODEL_OR_METHOD", "numerical_method_id")
    if route is None:
        _issue(issues, "UNSUPPORTED_FEATURE_COMBINATION", "applicability_rule_id")
    term_ids = proposal.get("term_ids")
    if not isinstance(term_ids, list) or not term_ids or not all(_id(x) for x in term_ids):
        _issue(issues, "UNSUPPORTED_FEATURE_COMBINATION", "term_ids")
    if proposal.get("catalog_version") != catalogs.model_version:
        _issue(issues, "CATALOG_VERSION_MISMATCH", "catalog_version")
    if proposal.get("rules_version") != catalogs.route_version:
        _issue(issues, "RULES_VERSION_MISMATCH", "rules_version")
    if route and (product_code not in route["product_codes"] or
                  model_id != route["model_id"] or method_id not in route["method_ids"]):
        _issue(issues, "UNSUPPORTED_FEATURE_COMBINATION", "applicability_rule_id")
    if product and model and (model_id not in product["candidate_model_ids"] or
                              product_code not in model["applicable_product_codes"]):
        _issue(issues, "UNSUPPORTED_FEATURE_COMBINATION", "pricing_model_id")
    if model and method and method_id not in model["allowed_method_ids"]:
        _issue(issues, "UNSUPPORTED_FEATURE_COMBINATION", "numerical_method_id")
    if (route and product and model and method and
            (route["status"] != "ENABLED" or product["support_status"] != "SUPPORTED" or
             model["status"] != "SUPPORTED" or not model["selection_enabled"] or
             method["status"] != "SUPPORTED")):
        _issue(issues, "ROUTE_NOT_ENABLED", "applicability_rule_id")
    if not issues and condition_checker is None:
        _issue(issues, "APPLICABILITY_CHECK_UNAVAILABLE", "applicability_rule_id")
    elif not issues:
        checked = condition_checker(route, proposal)
        if not isinstance(checked, GateDecision):
            _issue(issues, "APPLICABILITY_CHECK_UNAVAILABLE", "applicability_rule_id")
        else:
            issues.extend(checked.issues)
    return GateDecision(tuple(issues))


def _digest(value: object) -> str | None:
    try:
        serialized = json.dumps(value, sort_keys=True, ensure_ascii=False,
                                separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError):
        return None
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _source_indexes(input_bundle: Mapping) -> tuple[dict, dict]:
    sources = {x["source_record_id"]: x for x in _items(input_bundle, "source_refs")
               if isinstance(x, Mapping) and _id(x.get("source_record_id"))}
    permissions = {x["permission_id"]: x for x in _items(input_bundle, "permission_records")
                   if isinstance(x, Mapping) and _id(x.get("permission_id"))}
    return sources, permissions


def _source_allowed(source_id: object, permission_id: object, sources: Mapping,
                    permissions: Mapping, right: str) -> bool:
    source = _record(_lookup(sources, source_id))
    permission = _record(_lookup(permissions, permission_id))
    return bool(source and permission and source.get("permission_ref") == permission_id
                and permission.get(right) == "ALLOWED")


def _check_fields(fields: object, names: set[str], path: str, issues: list[GateIssue],
                  sources: Mapping, permissions: Mapping, na_rules: Mapping[str, str]) -> None:
    fields = _record(fields)
    for name in sorted(names, key=str):
        if not _id(name):
            _issue(issues, "CONTRACT_INCOMPLETE", path + ".invalid_field_name")
            continue
        key = f"{path}.{name}"
        field = _record(fields.get(name))
        if not field:
            _issue(issues, "CONTRACT_INCOMPLETE", key)
            continue
        status = field.get("field_status")
        if status == "NOT_APPLICABLE":
            if (name not in na_rules or field.get("verification_method") != na_rules[name] or
                    field.get("verification_status") != "NOT_APPLICABLE" or
                    field.get("value") is not None):
                _issue(issues, "CONTRACT_INCOMPLETE", key)
        elif (not _id(status) or
              status not in {"PUBLIC_CORROBORATED", "USER_PROVIDED_UNCORROBORATED"}
              or not _known_value(field.get("value")) or
              field.get("verification_status") != "CHECKED"):
            _issue(issues, "CONTRACT_INCOMPLETE", key)
        if not _source_allowed(field.get("source_ref"), field.get("permission_ref"),
                               sources, permissions, "internal_calculation"):
            _issue(issues, "SOURCE_PERMISSION_GAP", key)


def validate_contract_draft(
    input_bundle: Mapping,
    draft: Mapping,
    catalogs: GateCatalogs,
    *,
    event_checker: Callable[[Mapping, Mapping], GateDecision] | None = None,
    economic_checker: Callable[[Mapping, Mapping], GateDecision] | None = None,
    context_checker: Callable[[Mapping, Mapping], GateDecision] | None = None,
) -> GateDecision:
    """Check sourced terms, references and immutable hashes; never infer missing terms."""
    from .term_checks import check_event_structure, check_leg_bindings, check_venue_structure

    input_bundle, draft = _record(input_bundle), _record(draft)
    issues: list[GateIssue] = []
    if (input_bundle.get("kind") != "DerivativeInputBundle" or
            input_bundle.get("producer_node") != "RISKCASE" or
            input_bundle.get("schema_version") != "2.0"):
        _issue(issues, "CONTRACT_INCOMPLETE", "input_bundle.kind")
    for key in ("company_id", "generation_id", "input_hash"):
        if not _id(input_bundle.get(key)) or (key != "company_id" and draft.get(key) != input_bundle.get(key)):
            _issue(issues, "CONTRACT_INCOMPLETE", key)
    for key in ("contract_draft_id", "contract_draft_version", "exposure_id", "proposal_id"):
        if not _id(draft.get(key)):
            _issue(issues, "CONTRACT_INCOMPLETE", key)
    if draft.get("status") != "COMPLETE_FOR_REVIEW" or draft.get("missing_term_paths"):
        _issue(issues, "CONTRACT_INCOMPLETE", "status")
    if draft.get("review_status") not in catalogs.contract_rules["review_statuses"]:
        _issue(issues, "CONTRACT_INCOMPLETE", "review_status")
    sources, permissions = _source_indexes(input_bundle)
    declared_sources = _items(draft, "source_refs")
    if not declared_sources:
        _issue(issues, "CONTRACT_INCOMPLETE", "source_refs")
    if len(_ids(declared_sources)) != len(declared_sources):
        _issue(issues, "CONTRACT_INCOMPLETE", "source_refs")
    for index, source_id in enumerate(declared_sources):
        source = _record(_lookup(sources, source_id))
        if not source or not _source_allowed(source_id, source.get("permission_ref"),
                                              sources, permissions, "internal_calculation"):
            _issue(issues, "SOURCE_PERMISSION_GAP", f"source_refs.{index}")
    required_contract = set(catalogs.contract_rules["global_required_contract_fields"])
    _check_fields(draft.get("fields"), required_contract, "fields", issues,
                  sources, permissions, {})
    legs = _items(draft, "legs")
    if not legs:
        _issue(issues, "CONTRACT_INCOMPLETE", "legs")
    terms = {(_record(term).get("term_id"), _record(term).get("term_version")): term
             for term in _items(input_bundle, "terms_catalog")
             if isinstance(term, Mapping) and _id(term.get("term_id")) and _id(term.get("term_version"))}
    contexts = {item["context_id"]: item for item in _items(input_bundle, "contracting_contexts")
                if isinstance(item, Mapping) and _id(item.get("context_id"))}
    referenced_terms = []
    referenced_contexts = []
    strategy_term = {}
    strategy_id = draft.get("strategy_term_id")
    strategy_version = draft.get("strategy_term_version")
    if "strategy_term_id" not in draft or "strategy_term_version" not in draft:
        _issue(issues, "CONTRACT_INCOMPLETE", "strategy_term_id")
    elif strategy_id is None and strategy_version is not None:
        _issue(issues, "CONTRACT_INCOMPLETE", "strategy_term_version")
    elif strategy_id is not None:
        strategy_term = _record(terms.get((strategy_id, strategy_version))) if (
            _id(strategy_id) and _id(strategy_version)) else {}
        strategy_product = _lookup(catalogs.products, strategy_term.get("product_code"))
        combination_codes = {code for route in catalogs.routes.values()
                             if "COMBINATION_BY_LEG" in route["rule_id"]
                             for code in route["product_codes"]}
        if not strategy_term or not strategy_product or strategy_term.get("product_code") not in combination_codes:
            _issue(issues, "CONTRACT_INCOMPLETE", "strategy_term_id")
        else:
            referenced_terms.append(strategy_term)
            required = set(catalogs.required_term_fields) | set(strategy_product["required_term_fields"])
            required.update(ref for event in _items(strategy_term, "events")
                            for key in ("schedule_ref", "rule_ref")
                            if _id(ref := _record(event).get(key)))
            _check_fields(strategy_term.get("fields"), required, "strategy_term.fields",
                          issues, sources, permissions, {})
            for check in check_event_structure(strategy_term).issues:
                _issue(issues, check.code, "strategy_term." + check.path)
            if not _source_allowed(strategy_term.get("source_ref"),
                                   strategy_term.get("permission_ref"), sources,
                                   permissions, "internal_calculation"):
                _issue(issues, "SOURCE_PERMISSION_GAP", "strategy_term.source_ref")
            strategy_context = _record(_lookup(contexts, strategy_term.get("contracting_context_ref")))
            for check in check_venue_structure(strategy_term, strategy_context).issues:
                _issue(issues, check.code, "strategy_term." + check.path)
            if not strategy_context:
                _issue(issues, "CONTRACT_INCOMPLETE", "strategy_term.contracting_context_ref")
            else:
                referenced_contexts.append(strategy_context)
                venue = next((x for x in catalogs.contract_rules["venue_conditions"]
                              if x["venue_type"] == strategy_term.get("venue_type")), None)
                context_fields = required_contract | set(venue["required_context"] if venue else ())
                _check_fields(strategy_context.get("fields"), context_fields,
                              "strategy_term.context.fields", issues, sources, permissions, {})
                if _record(draft.get("fields")) != _record(strategy_context.get("fields")):
                    _issue(issues, "CONTRACT_INCOMPLETE", "fields")
                if context_checker is None:
                    _issue(issues, "CONTRACT_INCOMPLETE", "strategy_term.context.semantics")
                else:
                    checked = context_checker(strategy_term, strategy_context)
                    issues.extend(checked.issues if isinstance(checked, GateDecision) else
                                  (GateIssue("CONTRACT_INCOMPLETE", "strategy_term.context.semantics"),))
            if event_checker is None:
                _issue(issues, "CONTRACT_INCOMPLETE", "strategy_term.event_semantics")
            else:
                checked = event_checker(strategy_term, draft)
                issues.extend(checked.issues if isinstance(checked, GateDecision) else
                              (GateIssue("CONTRACT_INCOMPLETE", "strategy_term.event_semantics"),))
            if economic_checker is None:
                _issue(issues, "CONTRACT_INCOMPLETE", "strategy_term.combination_economics")
            else:
                checked = economic_checker(strategy_term, draft)
                issues.extend(checked.issues if isinstance(checked, GateDecision) else
                              (GateIssue("CONTRACT_INCOMPLETE", "strategy_term.combination_economics"),))
    for index, leg in enumerate(legs):
        leg = _record(leg)
        prefix = f"legs.{index}"
        if not _id(leg.get("position_side")) or leg.get("position_side") not in {"LONG", "SHORT"}:
            _issue(issues, "CONTRACT_INCOMPLETE", prefix + ".position_side")
        term_key = (leg.get("term_id"), leg.get("term_version"))
        term = _record(terms.get(term_key)) if all(_id(x) for x in term_key) else {}
        product_code = term.get("product_code")
        na_rules = {rule["field_name"]: rule["rule_id"]
                    for rule in catalogs.contract_rules.get("not_applicable_rules", [])
                    if product_code in rule["product_codes"]} if _id(product_code) else {}
        leg_fields = set(catalogs.contract_rules["global_required_leg_fields"])
        leg_fields.update(_record(leg.get("fields")))
        _check_fields(leg.get("fields"), leg_fields,
                      prefix + ".fields", issues, sources, permissions, na_rules)
        if not term:
            _issue(issues, "CONTRACT_INCOMPLETE", prefix + ".term_id")
            continue
        referenced_terms.append(term)
        for check in check_leg_bindings(term, leg).issues:
            _issue(issues, check.code, prefix + "." + check.path)
        for check in check_event_structure(term).issues:
            _issue(issues, check.code, prefix + ".term." + check.path)
        product = _lookup(catalogs.products, term.get("product_code"))
        if not product:
            _issue(issues, "CONTRACT_INCOMPLETE", prefix + ".product_code")
            continue
        term_fields = set(catalogs.required_term_fields)
        term_fields.update(product["required_term_fields"])
        term_fields.update(source for source in _record(leg.get("field_bindings")).values()
                           if _id(source))
        term_fields.update(ref for event in _items(term, "events")
                           for key in ("schedule_ref", "rule_ref")
                           if _id(ref := _record(event).get(key)))
        _check_fields(term.get("fields"), term_fields, prefix + ".term.fields", issues,
                      sources, permissions, na_rules)
        for name in ("payoff_definition", "observation_schedule", "exercise_rule",
                     "settlement_rule", "premium_and_fees"):
            if _record(leg.get("fields")).get(name) != _record(term.get("fields")).get(name):
                _issue(issues, "CONTRACT_INCOMPLETE", prefix + ".fields." + name)
        if economic_checker is None:
            _issue(issues, "CONTRACT_INCOMPLETE", prefix + ".economic_mapping")
        else:
            checked = economic_checker(term, leg)
            issues.extend(checked.issues if isinstance(checked, GateDecision) else
                          (GateIssue("CONTRACT_INCOMPLETE", prefix + ".economic_mapping"),))
        context = _record(_lookup(contexts, term.get("contracting_context_ref")))
        for check in check_venue_structure(term, context).issues:
            _issue(issues, check.code, prefix + "." + check.path)
        if not context or context.get("venue_type") != term.get("venue_type"):
            _issue(issues, "CONTRACT_INCOMPLETE", prefix + ".contracting_context_ref")
        else:
            referenced_contexts.append(context)
            venue = next((x for x in catalogs.contract_rules["venue_conditions"]
                          if x["venue_type"] == term.get("venue_type")), None)
            context_fields = required_contract | set(venue["required_context"] if venue else ())
            _check_fields(context.get("fields"), context_fields,
                          prefix + ".context.fields", issues, sources, permissions, {})
            if _record(draft.get("fields")) != _record(context.get("fields")):
                _issue(issues, "CONTRACT_INCOMPLETE", "fields")
            if context_checker is None:
                _issue(issues, "CONTRACT_INCOMPLETE", prefix + ".context.semantics")
            else:
                checked = context_checker(term, context)
                issues.extend(checked.issues if isinstance(checked, GateDecision) else
                              (GateIssue("CONTRACT_INCOMPLETE", prefix + ".context.semantics"),))
        if not _items(term, "events"):
            _issue(issues, "CONTRACT_INCOMPLETE", prefix + ".term.events")
        exercise_field = _record(_record(leg.get("fields")).get("exercise_rule"))
        if (exercise_field.get("verification_method") == "LINEAR_NO_EXERCISE" and
                any(_record(event).get("event_type") == "EXERCISE"
                    for event in _items(term, "events"))):
            _issue(issues, "CONTRACT_INCOMPLETE", prefix + ".fields.exercise_rule")
        if not _source_allowed(term.get("source_ref"), term.get("permission_ref"),
                               sources, permissions, "internal_calculation"):
            _issue(issues, "SOURCE_PERMISSION_GAP", prefix + ".term.source_ref")
        if event_checker is None:
            _issue(issues, "CONTRACT_INCOMPLETE", prefix + ".term.event_semantics")
        else:
            checked = event_checker(term, leg)
            if not isinstance(checked, GateDecision):
                _issue(issues, "CONTRACT_INCOMPLETE", prefix + ".term.event_semantics")
            else:
                issues.extend(checked.issues)
    if referenced_terms and (not _hash(draft.get("terms_hash")) or
                             draft.get("terms_hash") != _digest(referenced_terms)):
        _issue(issues, "CONTRACT_INCOMPLETE", "terms_hash")
    if referenced_terms:
        referenced_sources = {term.get("source_ref") for term in referenced_terms}
        for group in [draft.get("fields"), *(leg.get("fields") for leg in legs if isinstance(leg, Mapping)),
                      *(term.get("fields") for term in referenced_terms),
                      *(context.get("fields") for context in referenced_contexts)]:
            referenced_sources.update(_record(field).get("source_ref")
                                      for field in _record(group).values() if isinstance(field, Mapping))
        if not referenced_sources <= _ids(declared_sources):
            _issue(issues, "CONTRACT_INCOMPLETE", "source_refs")
    if draft:
        body = {key: value for key, value in draft.items()
                if key not in {"contract_hash", "review_status"}}
        if not _hash(draft.get("contract_hash")) or draft.get("contract_hash") != _digest(body):
            _issue(issues, "CONTRACT_INCOMPLETE", "contract_hash")
    return GateDecision(tuple(issues))


def validate_report_handoff(
    input_bundle: Mapping,
    output_bundle: Mapping,
    catalogs: GateCatalogs,
    *,
    event_checker: Callable[[Mapping, Mapping], GateDecision] | None = None,
    economic_checker: Callable[[Mapping, Mapping], GateDecision] | None = None,
    context_checker: Callable[[Mapping, Mapping], GateDecision] | None = None,
    condition_checker: Callable[[dict, Mapping], GateDecision] | None = None,
    numerical_checker: Callable[[Mapping, Mapping], GateDecision] | None = None,
    ranking_checker: Callable[[Mapping, Mapping], GateDecision] | None = None,
    export: bool = False,
) -> GateDecision:
    """Reject stale or unverified Derivatives bundles before DerivReport reads them."""
    input_bundle, output_bundle = _record(input_bundle), _record(output_bundle)
    issues: list[GateIssue] = []
    if (input_bundle.get("kind") != "DerivativeInputBundle" or
            output_bundle.get("kind") != "DerivativesBundle" or
            input_bundle.get("schema_version") != "2.0" or
            output_bundle.get("schema_version") != "2.0" or
            input_bundle.get("producer_node") != "RISKCASE" or
            output_bundle.get("producer_node") != "DERIVATIVE"):
        _issue(issues, "REPORT_HANDOFF_REJECTED", "kind")
    for key in ("task_id", "company_id", "as_of", "generation_id", "input_version", "input_hash"):
        value = input_bundle.get(key)
        if key == "input_version":
            valid = type(value) is int and value >= 1
        elif key == "input_hash":
            valid = _hash(value)
        else:
            valid = _id(value)
        if not valid or output_bundle.get(key) != input_bundle.get(key):
            _issue(issues, "STALE_GENERATION", key)
    if (not _id(input_bundle.get("bundle_id")) or
            output_bundle.get("input_bundle_id") != input_bundle.get("bundle_id") or
            output_bundle.get("case_bundle_id") != input_bundle.get("case_bundle_id")):
        _issue(issues, "REPORT_HANDOFF_REJECTED", "input_bundle_id")
    if output_bundle.get("applicability_rules_version") != catalogs.route_version:
        _issue(issues, "REPORT_HANDOFF_REJECTED", "applicability_rules_version")
    if output_bundle.get("contract_rules_version") != catalogs.contract_version:
        _issue(issues, "REPORT_HANDOFF_REJECTED", "contract_rules_version")
    proposals = {p["proposal_id"]: p for p in _items(output_bundle, "proposals")
                 if isinstance(p, Mapping) and _id(p.get("proposal_id"))}
    drafts = {d["contract_draft_id"]: d for d in _items(output_bundle, "contract_drafts")
              if isinstance(d, Mapping) and _id(d.get("contract_draft_id"))}
    runs = {r["model_run_id"]: r for r in _items(output_bundle, "model_runs")
            if isinstance(r, Mapping) and _id(r.get("model_run_id"))}
    results = {r["result_id"]: r for r in _items(output_bundle, "analysis_results")
               if isinstance(r, Mapping) and _id(r.get("result_id"))}
    validations = {v["validation_record_id"]: v for v in _items(output_bundle, "validation_records")
                   if isinstance(v, Mapping) and _id(v.get("validation_record_id"))}
    terms = {t["term_id"]: t for t in _items(input_bundle, "terms_catalog")
             if isinstance(t, Mapping) and _id(t.get("term_id"))}
    markets = {m["market_snapshot_id"]: m for m in _items(input_bundle, "market_snapshots")
               if isinstance(m, Mapping) and _id(m.get("market_snapshot_id"))}
    for name, index in (("proposals", proposals), ("contract_drafts", drafts),
                        ("model_runs", runs), ("analysis_results", results),
                        ("validation_records", validations)):
        if len(index) != len(_items(output_bundle, name)):
            _issue(issues, "REPORT_HANDOFF_REJECTED", name)
    for name, index in (("terms_catalog", terms), ("market_snapshots", markets)):
        if len(index) != len(_items(input_bundle, name)):
            _issue(issues, "REPORT_HANDOFF_REJECTED", name)
    sources, permissions = _source_indexes(input_bundle)
    recommendations = output_bundle.get("recommendations")
    if not isinstance(recommendations, list):
        _issue(issues, "REPORT_HANDOFF_REJECTED", "recommendations")
        recommendations = []
    raw_inputs = _items(input_bundle, "exposure_inputs")
    assessments = _items(output_bundle, "exposure_assessments")
    derived = _items(output_bundle, "exposures")
    raw_ids = [_record(x).get("exposure_input_id") for x in raw_inputs]
    assessed_ids = [_record(x).get("exposure_input_id") for x in assessments]
    exposure_ids = [_record(x).get("exposure_id") for x in derived]
    raw_by_id = {_record(x).get("exposure_input_id"): _record(x) for x in raw_inputs
                 if _id(_record(x).get("exposure_input_id"))}
    assessment_by_input = {_record(x).get("exposure_input_id"): _record(x)
                           for x in assessments
                           if _id(_record(x).get("exposure_input_id"))}
    derived_by_id = {_record(x).get("exposure_id"): _record(x) for x in derived
                     if _id(_record(x).get("exposure_id"))}
    output_gaps = (_items(output_bundle, "data_gaps") +
                   _items(output_bundle, "supplement_requests"))
    anchored_gap_paths = {
        (_record(gap).get("exposure_input_id"), _record(gap).get("risk_path_id"),
         _record(gap).get("field_path")) for gap in output_gaps
        if (_id(_record(gap).get("exposure_input_id")) and
            _id(_record(gap).get("risk_path_id")) and
            _id(_record(gap).get("field_path")))
    }
    if (not isinstance(input_bundle.get("exposure_inputs"), list) or not raw_ids or
            len(_ids(raw_ids)) != len(raw_ids) or
            not isinstance(output_bundle.get("exposure_assessments"), list) or
            len(_ids(assessed_ids)) != len(assessed_ids) or
            _ids(raw_ids) != _ids(assessed_ids)):
        _issue(issues, "REPORT_HANDOFF_REJECTED", "exposure_assessments.coverage")
    if (not isinstance(output_bundle.get("exposures"), list) or
            len(_ids(exposure_ids)) != len(exposure_ids)):
        _issue(issues, "REPORT_HANDOFF_REJECTED", "exposures")
    assessment_exposure_ids: list[str] = []
    for index, item in enumerate(assessments):
        assessment = _record(item)
        source = _record(_lookup(raw_by_id, assessment.get("exposure_input_id")))
        refs = _items(assessment, "exposure_ids")
        status = assessment.get("status")
        if (not source or assessment.get("risk_path_id") != source.get("risk_path_id") or
                status not in ("DETERMINED", "INPUT_GAP", "DIRECTION_CONFLICT") or
                not isinstance(assessment.get("exposure_ids"), list) or
                len(_ids(refs)) != len(refs) or
                (status == "DETERMINED" and not refs) or
                (status != "DETERMINED" and refs)):
            _issue(issues, "REPORT_HANDOFF_REJECTED", f"exposure_assessments.{index}")
        if any(assessment.get("exposure_input_id") not in
               _items(_record(_lookup(derived_by_id, ref)), "exposure_input_ids")
               for ref in refs):
            _issue(issues, "REPORT_HANDOFF_REJECTED",
                   f"exposure_assessments.{index}.exposure_ids")
        gap_paths = _items(assessment, "data_gap_paths")
        if status == "INPUT_GAP" and (not gap_paths or
                                       len(_ids(gap_paths)) != len(gap_paths) or
                                       any((assessment.get("exposure_input_id"),
                                            assessment.get("risk_path_id"), gap_path)
                                           not in anchored_gap_paths for gap_path in gap_paths)):
            _issue(issues, "REPORT_HANDOFF_REJECTED",
                   f"exposure_assessments.{index}.data_gap_paths")
        assessment_exposure_ids.extend(refs)
    if _ids(assessment_exposure_ids) != _ids(exposure_ids):
        _issue(issues, "REPORT_HANDOFF_REJECTED", "exposure_assessments.exposure_refs")
    for index, item in enumerate(derived):
        exposure = _record(item)
        refs = _items(exposure, "exposure_input_ids")
        linked = bool(refs) and len(_ids(refs)) == len(refs)
        for ref in refs:
            source = _record(_lookup(raw_by_id, ref))
            assessment = _record(_lookup(assessment_by_input, ref))
            if (not source or exposure.get("risk_path_id") != source.get("risk_path_id") or
                    (_id(source.get("commodity_id")) and
                     exposure.get("commodity_id") != source.get("commodity_id")) or
                    assessment.get("status") != "DETERMINED" or
                    exposure.get("exposure_id") not in _items(assessment, "exposure_ids")):
                linked = False
        if not linked:
            _issue(issues, "REPORT_HANDOFF_REJECTED", f"exposures.{index}.exposure_input_ids")
    recommendation_ids = [_record(x).get("exposure_id") for x in recommendations]
    if (len(_ids(recommendation_ids)) != len(recommendation_ids) or
            _ids(exposure_ids) != _ids(recommendation_ids)):
        _issue(issues, "REPORT_HANDOFF_REJECTED", "recommendations.exposure_coverage")
    for index, recommendation in enumerate(recommendations):
        rec = _record(recommendation)
        path = f"recommendations.{index}"
        if (not _id(rec.get("branch_status")) or
                rec.get("branch_status") not in {"QUANTIFIED", "QUALITATIVE_ONLY", "VALUATION_SUSPENDED"}):
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".branch_status")
            continue
        if not _id(rec.get("reason")):
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".reason")
        if rec.get("branch_status") != "QUANTIFIED":
            if any(not isinstance(rec.get(key), list) for key in
                   ("selected_contract_draft_ids", "model_run_ids", "analysis_result_ids")):
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".result_refs")
            if _items(rec, "selected_contract_draft_ids"):
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".selected_contract_draft_ids")
            if _items(rec, "model_run_ids") or _items(rec, "analysis_result_ids"):
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".unchecked_result_refs")
            continue
        selected = rec.get("selected_contract_draft_ids")
        if not isinstance(selected, list) or not selected:
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".selected_contract_draft_ids")
            selected = []
        if len(_ids(selected)) != len(selected):
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".selected_contract_draft_ids")
        selected_proposal_ids = set()
        for draft_id in selected:
            draft = _record(_lookup(drafts, draft_id))
            if not draft or draft.get("exposure_id") != rec.get("exposure_id"):
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".selected_contract_draft_ids")
                continue
            if _id(draft.get("proposal_id")):
                selected_proposal_ids.add(draft["proposal_id"])
            else:
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".proposal_id")
            if draft.get("review_status") == "REJECTED":
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".review_status")
            contract_check = validate_contract_draft(input_bundle, draft, catalogs,
                                                     event_checker=event_checker,
                                                     economic_checker=economic_checker,
                                                     context_checker=context_checker)
            issues.extend(contract_check.issues)
            for source_id in _items(draft, "source_refs"):
                source = _record(_lookup(sources, source_id))
                right = "export" if export else "report_display"
                if not _source_allowed(source_id, source.get("permission_ref"),
                                       sources, permissions, right):
                    _issue(issues, "SOURCE_PERMISSION_GAP", path + ".source_refs")
        if len(selected_proposal_ids) != 1 or None in selected_proposal_ids:
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".proposal_id")
            continue
        proposal_id = next(iter(selected_proposal_ids))
        proposal = _record(_lookup(proposals, proposal_id))
        if proposal.get("exposure_id") != rec.get("exposure_id") or proposal.get("branch_status") != "QUANTIFIED":
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".proposal_id")
        combination_codes = {code for route in catalogs.routes.values()
                             if "COMBINATION_BY_LEG" in route["rule_id"]
                             for code in route["product_codes"]}
        product_code = proposal.get("product_code")
        is_combination = _id(product_code) and product_code in combination_codes
        strategy_id = proposal.get("strategy_term_id")
        strategy_term = _record(_lookup(terms, strategy_id))
        if is_combination:
            if not strategy_term or strategy_term.get("product_code") != proposal.get("product_code"):
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".strategy_term_id")
            for draft_id in selected:
                draft = _record(_lookup(drafts, draft_id))
                if (draft.get("strategy_term_id") != strategy_id or
                        draft.get("strategy_term_version") != strategy_term.get("term_version")):
                    _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".strategy_term_id")
        elif strategy_id is not None or any(_record(_lookup(drafts, draft_id)).get("strategy_term_id")
                                            is not None for draft_id in selected):
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".strategy_term_id")
        proposal_terms = _ids(_items(proposal, "term_ids"))
        selected_term_ids = [leg.get("term_id") for draft_id in selected
                             for leg in _items(_record(_lookup(drafts, draft_id)), "legs")
                             if isinstance(leg, Mapping) and _id(leg.get("term_id"))]
        if (not proposal_terms or len(proposal_terms) != len(_items(proposal, "term_ids")) or
                _ids(selected_term_ids) != proposal_terms or
                len(_ids(selected_term_ids)) != len(selected_term_ids)):
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".selected_contract_draft_ids")
        run_ids = rec.get("model_run_ids")
        if not isinstance(run_ids, list) or not run_ids:
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".model_run_ids")
            run_ids = []
        if len(_ids(run_ids)) != len(run_ids):
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".model_run_ids")
        covered_run_terms: set[str] = set()
        for run_id in run_ids:
            run = _record(_lookup(runs, run_id))
            if (run.get("input_hash") != input_bundle.get("input_hash") or
                    run.get("validation_status") != "CHECKED" or
                    run.get("applicability_status") != "CHECKED"):
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".model_run_ids")
                continue
            model_proposal = _record(run.get("model_proposal"))
            term_ids = _items(model_proposal, "term_ids")
            covered_run_terms.update(_ids(term_ids))
            resolved = [_lookup(terms, term_id) for term_id in term_ids]
            expected_leg_code = "VANILLA_OPTION" if is_combination else proposal.get("product_code")
            if (not _id(expected_leg_code) or len(_ids(term_ids)) != len(term_ids) or
                    any(term is None for term in resolved) or
                    any(_record(term).get("product_code") != expected_leg_code for term in resolved) or
                    not _ids(term_ids) <= proposal_terms or
                    _items(run, "term_ids") != term_ids or
                    _items(run, "term_version_refs") !=
                    [term.get("term_version") for term in resolved if isinstance(term, Mapping)]):
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".model_run_ids")
            else:
                model_check = validate_model_proposal(model_proposal, proposal["product_code"],
                                                     catalogs, condition_checker=condition_checker)
                issues.extend(model_check.issues)
            market = _record(_lookup(markets, run.get("market_snapshot_id")))
            market_time, as_of = _time(market.get("observed_at")), _time(input_bundle.get("as_of"))
            if (not market or not _items(market, "quotes") or market_time is None or
                    as_of is None or market_time > as_of):
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".market_snapshot_id")
            else:
                for quote in _items(market, "quotes"):
                    for field in _record(_record(quote).get("fields")).values():
                        field = _record(field)
                        observed = _time(field.get("observed_at"))
                        source = _record(_lookup(sources, field.get("source_ref")))
                        obtained = _time(source.get("obtained_at"))
                        published = (_time(source.get("published_at"))
                                     if source.get("published_at") is not None else None)
                        if (field.get("verification_status") != "CHECKED" or
                                field.get("field_status") not in
                                ("PUBLIC_CORROBORATED", "USER_PROVIDED_UNCORROBORATED") or
                                observed is None or observed > as_of or
                                obtained is None or obtained > as_of or
                                (source.get("published_at") is not None and
                                 (published is None or published > as_of)) or
                                not _source_allowed(field.get("source_ref"),
                                                    field.get("permission_ref"), sources,
                                                    permissions, "internal_calculation")):
                            _issue(issues, "SOURCE_PERMISSION_GAP", path + ".market_snapshot_id")
            route = _record(_lookup(catalogs.routes, model_proposal.get("applicability_rule_id")))
            run_checks = set()
            for validation_id in _items(run, "validation_records"):
                validation = _record(_lookup(validations, validation_id))
                if (validation.get("status") != "PASS" or
                        validation.get("target_id") != run_id or
                        not _id(validation.get("check_id"))):
                    _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".model_run_ids")
                else:
                    run_checks.add(validation["check_id"])
            if not route or not set(route.get("checks", [])) <= run_checks:
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".model_run_ids")
        if covered_run_terms != proposal_terms:
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".model_run_ids")
        result_ids = rec.get("analysis_result_ids")
        if not isinstance(result_ids, list) or not result_ids:
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".analysis_result_ids")
            result_ids = []
        if len(_ids(result_ids)) != len(result_ids):
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".analysis_result_ids")
        checked_kinds = set()
        for result_id in result_ids:
            result = _record(_lookup(results, result_id))
            if (result.get("status") != "CHECKED" or
                    result.get("input_hash") != input_bundle.get("input_hash") or
                    result.get("exposure_id") != rec.get("exposure_id") or
                    result.get("proposal_id") != proposal_id or
                    not _items(result, "model_run_ids") or
                    not _ids(_items(result, "model_run_ids")) <= _ids(run_ids)):
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".analysis_result_ids")
                continue
            if _id(result.get("result_kind")):
                checked_kinds.add(result["result_kind"])
            if not _items(result, "metrics") or not _items(result, "validation_record_ids"):
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".analysis_result_ids")
            for metric in _items(result, "metrics"):
                metric = _record(metric)
                value = metric.get("value")
                metric_runs = _items(metric, "model_run_ids")
                if (not _finite_number(value) or not _id(metric.get("unit")) or
                        not _id(metric.get("calculation_version")) or
                        not metric_runs or len(_ids(metric_runs)) != len(metric_runs) or
                        not _ids(metric_runs) <= _ids(_items(result, "model_run_ids"))):
                    _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".metrics")
            if result.get("result_kind") == "STRESS" and not _id(result.get("scenario_set_id")):
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".scenario_set_id")
            result_checks = set()
            for validation_id in _items(result, "validation_record_ids"):
                validation = _record(_lookup(validations, validation_id))
                if (validation.get("status") != "PASS" or
                        validation.get("target_id") != result_id or
                        not _id(validation.get("check_id"))):
                    _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".validation_record_ids")
                else:
                    result_checks.add(validation["check_id"])
            required_checks = catalogs.contract_rules["result_validation_requirements"].get(
                result.get("result_kind"), ()) if _id(result.get("result_kind")) else ()
            if not required_checks or not set(required_checks) <= result_checks:
                _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".validation_record_ids")
        if not {"ENTERPRISE_PNL", "STRESS"} <= checked_kinds:
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".analysis_result_ids")
        if not rec.get("rank_trace") or ranking_checker is None:
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".rank_trace")
        else:
            checked = ranking_checker(input_bundle, rec)
            issues.extend(checked.issues if isinstance(checked, GateDecision) else
                          (GateIssue("REPORT_HANDOFF_REJECTED", path + ".rank_trace"),))
        if numerical_checker is None:
            _issue(issues, "REPORT_HANDOFF_REJECTED", path + ".numerical_validation")
        else:
            checked = numerical_checker(input_bundle, rec)
            issues.extend(checked.issues if isinstance(checked, GateDecision) else
                          (GateIssue("REPORT_HANDOFF_REJECTED", path + ".numerical_validation"),))
    if issues and "REPORT_HANDOFF_REJECTED" not in {issue.code for issue in issues}:
        _issue(issues, "REPORT_HANDOFF_REJECTED", "handoff")
    return GateDecision(tuple(issues))
