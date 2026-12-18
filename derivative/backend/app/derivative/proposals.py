"""Bounded intake for LLM ideas; numeric claims are never accepted.

Parsing a proposal does not authorize its route or establish valuation.
Only deterministic gates may later turn an idea into a checked calculation.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .gates import GateCatalogs
from .input_acceptance import check_field_claim


_CANDIDATE_KEYS = frozenset({
    "proposal_id", "exposure_id", "product_code", "strategy_term_id",
    "term_ids", "suitability_reason", "model_proposals",
})
_MODEL_KEYS = frozenset({
    "term_ids", "pricing_model_id", "numerical_method_id",
    "applicability_rule_id", "assumptions", "rationale",
    "catalog_version", "rules_version",
})


@dataclass(frozen=True)
class ModelChoice:
    term_ids: tuple[str, ...]
    model_id: str
    method_id: str
    route_id: str
    assumptions: tuple[str, ...]
    rationale: str


@dataclass(frozen=True)
class CandidateProposal:
    proposal_id: str
    exposure_id: str
    product_code: str
    strategy_term_id: str | None
    term_ids: tuple[str, ...]
    suitability_reason: str
    model_proposals: tuple[ModelChoice, ...]
    status: str = "UNVERIFIED"


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _ids(values: object) -> tuple[str, ...]:
    if (not isinstance(values, list) or not values or
            any(not _text(value) for value in values) or
            len(set(values)) != len(values)):
        raise ValueError("nonempty unique ID list required")
    return tuple(values)


def parse_llm_candidates(
    raw: Sequence[Mapping], allowed_exposure_ids: set[str],
    allowed_term_ids: set[str], catalogs: GateCatalogs,
) -> tuple[CandidateProposal, ...]:
    """Reject fabricated IDs, unchecked route combinations and numbers."""
    if (not isinstance(raw, (list, tuple)) or not raw or
            not isinstance(catalogs, GateCatalogs) or
            not isinstance(allowed_exposure_ids, set) or
            not isinstance(allowed_term_ids, set)):
        raise ValueError("bounded candidate list and static catalogs required")
    seen = set()
    parsed = []
    for candidate in raw:
        if not isinstance(candidate, Mapping) or set(candidate) != _CANDIDATE_KEYS:
            raise ValueError("candidate contains missing or untrusted fields")
        proposal_id = candidate["proposal_id"]
        exposure_id = candidate["exposure_id"]
        product_code = candidate["product_code"]
        term_ids = _ids(candidate["term_ids"])
        strategy_term_id = candidate["strategy_term_id"]
        if (not _text(proposal_id) or proposal_id in seen or
                exposure_id not in allowed_exposure_ids or
                product_code not in catalogs.products or
                not set(term_ids) <= allowed_term_ids or
                strategy_term_id is not None and strategy_term_id not in allowed_term_ids or
                not _text(candidate["suitability_reason"])):
            raise ValueError("candidate ID, term, product or reason is invalid")
        seen.add(proposal_id)
        choices = candidate["model_proposals"]
        if not isinstance(choices, list) or not choices:
            raise ValueError("each candidate needs model choices")
        covered = []
        parsed_choices = []
        for choice in choices:
            if not isinstance(choice, Mapping) or set(choice) != _MODEL_KEYS:
                raise ValueError("model choice contains missing or untrusted fields")
            choice_terms = _ids(choice["term_ids"])
            model_id = choice["pricing_model_id"]
            method_id = choice["numerical_method_id"]
            route_id = choice["applicability_rule_id"]
            model = catalogs.models.get(model_id)
            method = catalogs.methods.get(method_id)
            route = catalogs.routes.get(route_id)
            if (not set(choice_terms) <= set(term_ids) or
                    model is None or method is None or route is None or
                    product_code not in model.get("applicable_product_codes", ()) or
                    product_code not in route.get("product_codes", ()) or
                    route.get("model_id") != model_id or
                    method_id not in route.get("method_ids", ()) or
                    method_id not in model.get("allowed_method_ids", ()) or
                    choice["catalog_version"] != catalogs.model_version or
                    choice["rules_version"] != catalogs.route_version or
                    not _text(choice["rationale"]) or
                    not isinstance(choice["assumptions"], list) or
                    any(not _text(item) for item in choice["assumptions"])):
                raise ValueError("model choice does not match the catalogs")
            covered.extend(choice_terms)
            parsed_choices.append(ModelChoice(
                choice_terms, model_id, method_id, route_id,
                tuple(choice["assumptions"]), choice["rationale"]))
        if len(covered) != len(term_ids) or set(covered) != set(term_ids):
            raise ValueError("every term needs exactly one model choice")
        parsed.append(CandidateProposal(
            proposal_id, exposure_id, product_code, strategy_term_id,
            term_ids, candidate["suitability_reason"], tuple(parsed_choices)))
    return tuple(parsed)


def project_model_fields(
    claims: Mapping[str, Mapping], sources: Mapping[str, Mapping],
    permissions: Mapping[str, Mapping], as_of: str,
) -> dict[str, object]:
    """Expose only sourced, checked facts with model-transfer permission."""
    if not isinstance(claims, Mapping):
        raise ValueError("field claims must be a mapping")
    projected = {}
    for name, claim in claims.items():
        if not _text(name):
            raise ValueError("field name is required")
        if (isinstance(claim, Mapping) and
                claim.get("field_status") not in ("UNKNOWN", "NOT_APPLICABLE") and
                check_field_claim(claim, sources, permissions, as_of,
                                  use="model_transfer").accepted):
            projected[name] = claim["value"]
    return projected
