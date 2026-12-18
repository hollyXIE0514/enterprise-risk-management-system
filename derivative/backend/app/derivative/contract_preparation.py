"""Assemble review drafts only from exact RiskCase terms and contexts.

No economic, operational or legal clause is supplied by a default. The
existing contract gate decides whether the assembled version can be marked
COMPLETE_FOR_REVIEW; absent code-owned semantic checkers fail closed.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy

from .gates import (
    GateCatalogs, GateDecision, _digest, validate_contract_draft,
)


def _records(value: object, key: str) -> list[Mapping]:
    records = value.get(key) if isinstance(value, Mapping) else None
    return [item for item in records if isinstance(item, Mapping)] if isinstance(records, list) else []


def _id(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def prepare_contract_draft(
    input_bundle: Mapping, exposure_id: str, proposal_id: str,
    leg_specs: Sequence[Mapping], catalogs: GateCatalogs, *,
    draft_id: str, draft_version: str,
    strategy_term_id: str | None = None,
    strategy_term_version: str | None = None,
    event_checker: Callable[[Mapping, Mapping], GateDecision] | None = None,
    economic_checker: Callable[[Mapping, Mapping], GateDecision] | None = None,
    context_checker: Callable[[Mapping, Mapping], GateDecision] | None = None,
) -> tuple[dict, GateDecision]:
    """Copy bound fields, hash the exact version and return gate findings."""
    if (not isinstance(input_bundle, Mapping) or
            not isinstance(leg_specs, (tuple, list)) or
            not isinstance(catalogs, GateCatalogs) or
            any(not _id(x) for x in (exposure_id, proposal_id,
                                      draft_id, draft_version))):
        raise ValueError("explicit draft identity, terms and catalogs required")
    terms = {}
    for item in _records(input_bundle, "terms_catalog"):
        key = (item.get("term_id"), item.get("term_version"))
        if not all(_id(part) for part in key):
            continue
        if key in terms:
            raise ValueError("duplicate term ID and version")
        terms[key] = item
    contexts = {}
    for item in _records(input_bundle, "contracting_contexts"):
        key = item.get("context_id")
        if not _id(key):
            continue
        if key in contexts:
            raise ValueError("duplicate contracting context ID")
        contexts[key] = item
    strategy = None
    if strategy_term_id is not None:
        if not _id(strategy_term_id) or not _id(strategy_term_version):
            raise ValueError("strategy term needs an explicit ID and version")
        strategy = terms.get((strategy_term_id, strategy_term_version))
    elif strategy_term_version is not None:
        raise ValueError("strategy term version needs a strategy term ID")
    referenced_terms = [strategy] if strategy is not None else []
    legs = []
    selected_contexts = []
    sources = set()
    seen_leg_ids = set()
    for spec in leg_specs:
        if not isinstance(spec, Mapping):
            raise ValueError("each leg needs an explicit binding record")
        leg_id = spec.get("leg_id")
        if not _id(leg_id) or leg_id in seen_leg_ids:
            raise ValueError("leg IDs must be unique and nonempty")
        seen_leg_ids.add(leg_id)
        bindings = spec.get("field_bindings")
        if not isinstance(bindings, Mapping) or not bindings:
            raise ValueError("each leg needs explicit field bindings")
        if any(not _id(target) or not _id(source)
               for target, source in bindings.items()):
            raise ValueError("field binding names must be explicit")
        term = terms.get((spec.get("term_id"), spec.get("term_version")))
        source_fields = term.get("fields") if isinstance(term, Mapping) else None
        source_fields = source_fields if isinstance(source_fields, Mapping) else {}
        copied_fields = {target: deepcopy(source_fields[source])
                         for target, source in bindings.items()
                         if source in source_fields}
        legs.append({
            "leg_id": leg_id,
            "term_id": spec.get("term_id"),
            "term_version": spec.get("term_version"),
            "position_side": spec.get("position_side"),
            "field_bindings": dict(bindings),
            "fields": copied_fields,
        })
        if term is not None:
            referenced_terms.append(term)
            if _id(term.get("source_ref")):
                sources.add(term["source_ref"])
            context = contexts.get(term.get("contracting_context_ref"))
            if context is not None:
                selected_contexts.append(context)
    if strategy is not None and _id(strategy.get("source_ref")):
        sources.add(strategy["source_ref"])
    context = (selected_contexts[0] if selected_contexts and
               all(item == selected_contexts[0] for item in selected_contexts)
               else None)
    contract_fields = deepcopy(context.get("fields")) if context is not None else {}
    if not isinstance(contract_fields, dict):
        contract_fields = {}
    for item in [*referenced_terms, *selected_contexts]:
        if _id(item.get("source_ref")):
            sources.add(item["source_ref"])
        fields = item.get("fields")
        if isinstance(fields, Mapping):
            sources.update(field.get("source_ref") for field in fields.values()
                           if isinstance(field, Mapping) and _id(field.get("source_ref")))
    for leg in legs:
        sources.update(field.get("source_ref") for field in leg["fields"].values()
                       if isinstance(field, Mapping) and _id(field.get("source_ref")))
    draft = {
        "contract_draft_id": draft_id,
        "contract_draft_version": draft_version,
        "exposure_id": exposure_id,
        "proposal_id": proposal_id,
        "strategy_term_id": strategy_term_id,
        "strategy_term_version": strategy_term_version,
        "generation_id": input_bundle.get("generation_id"),
        "input_hash": input_bundle.get("input_hash"),
        "terms_hash": _digest(referenced_terms),
        "contract_hash": "",
        "status": "COMPLETE_FOR_REVIEW",
        "review_status": "PENDING",
        "legs": legs,
        "fields": contract_fields,
        "missing_term_paths": [],
        "source_refs": sorted(sources),
    }
    draft["contract_hash"] = _digest({key: value for key, value in draft.items()
                                       if key not in {"contract_hash", "review_status"}})
    decision = validate_contract_draft(
        input_bundle, draft, catalogs, event_checker=event_checker,
        economic_checker=economic_checker, context_checker=context_checker)
    if not decision.accepted:
        draft["status"] = "CONTRACT_INCOMPLETE"
        draft["missing_term_paths"] = list(dict.fromkeys(
            issue.path for issue in decision.issues))
        draft["contract_hash"] = _digest({key: value for key, value in draft.items()
                                           if key not in {"contract_hash", "review_status"}})
    return draft, decision
