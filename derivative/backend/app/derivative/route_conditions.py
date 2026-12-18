"""Code-owned route conditions; conditions without evaluators fail closed."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from .gates import GateDecision, GateIssue, _source_allowed, _source_indexes


def _record(value: object) -> Mapping:
    return value if isinstance(value, Mapping) else {}


def _id(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def _verified_value(term: Mapping, name: str, input_bundle: Mapping) -> object:
    field = _record(_record(term.get("fields")).get(name))
    if (field.get("verification_status") != "CHECKED" or
            field.get("field_status") not in
            ("PUBLIC_CORROBORATED", "USER_PROVIDED_UNCORROBORATED")):
        return None
    sources, permissions = _source_indexes(input_bundle)
    if not _source_allowed(field.get("source_ref"), field.get("permission_ref"),
                           sources, permissions, "internal_calculation"):
        return None
    return field.get("value")


def _style(term: Mapping, input_bundle: Mapping) -> str | None:
    style = _record(_verified_value(term, "exercise_rule", input_bundle)).get("style")
    return style if style in ("EUROPEAN", "AMERICAN", "BERMUDAN") else None


def _one_european_vanilla(terms: Sequence[Mapping], _proposal: Mapping,
                          input_bundle: Mapping) -> bool | None:
    if not terms:
        return None
    if len(terms) != 1 or terms[0].get("product_code") != "VANILLA_OPTION":
        return False
    style = _style(terms[0], input_bundle)
    return style == "EUROPEAN" if style else None


def _each_european_vanilla(terms: Sequence[Mapping], _proposal: Mapping,
                           input_bundle: Mapping) -> bool | None:
    if not terms:
        return None
    if any(term.get("product_code") != "VANILLA_OPTION" for term in terms):
        return False
    styles = [_style(term, input_bundle) for term in terms]
    return all(style == "EUROPEAN" for style in styles) if all(styles) else None


def _early_exercise(terms: Sequence[Mapping], _proposal: Mapping,
                    input_bundle: Mapping) -> bool | None:
    if not terms:
        return None
    styles = [_style(term, input_bundle) for term in terms]
    return all(style in ("AMERICAN", "BERMUDAN") for style in styles) if all(styles) else None


def _future_underlying(terms: Sequence[Mapping], _proposal: Mapping,
                       input_bundle: Mapping) -> bool | None:
    if not terms:
        return None
    kinds = [_record(_verified_value(term, "underlying_index", input_bundle)).get("underlying_kind")
             for term in terms]
    return all(kind in ("FUTURE", "FORWARD") for kind in kinds) if all(kinds) else None


def _plain_mc_exercise(terms: Sequence[Mapping], proposal: Mapping,
                       input_bundle: Mapping) -> bool | None:
    if proposal.get("numerical_method_id") != "monte_carlo":
        return True
    if not terms:
        return None
    styles = [_style(term, input_bundle) for term in terms]
    return all(style == "EUROPEAN" for style in styles) if all(styles) else None


_IMPLEMENTED: dict[str, Callable[[Sequence[Mapping], Mapping, Mapping], bool | None]] = {
    "one_european_vanilla_leg": _one_european_vanilla,
    "each_leg_is_european_vanilla": _each_european_vanilla,
    "american_or_bermudan_exercise": _early_exercise,
    "futures_or_forward_underlying": _future_underlying,
    "monte_carlo_only_when_no_early_exercise": _plain_mc_exercise,
}


_CONDITION_IDS = (
    "actual_leg_directions_ratios_strikes_and_expiry_from_terms",
    "all_legs_share_compatible_settlement_and_market_snapshot",
    "all_operational_states_available",
    "all_underlyings_and_fixings_aligned",
    "american_or_bermudan_exercise",
    "arbitrage_checked_surface_and_forward_curve_available",
    "commodity_factors_identifiable_from_riskcase_inputs",
    "correlation_matrix_positive_semidefinite",
    "dated_fixing_quantity_payment_and_delivery_terms_complete",
    "each_leg_is_european_vanilla",
    "each_leg_satisfies_futures_european_black76",
    "each_leg_satisfies_futures_european_normal",
    "each_leg_satisfies_spot_european_gbm",
    "exercise_dates_and_resulting_position_defined",
    "factor_calibration_and_curve_repricing_checked",
    "factor_calibration_inputs_available",
    "forward_basis_and_discount_inputs_match_the_contract",
    "forward_curve_repriced",
    "full_event_and_seasoned_state_available",
    "futures_or_forward_underlying",
    "if_continuous_barrier_then_validated_monitoring_correction_or_exact_method",
    "inventory_capacity_rate_loss_and_nomination_terms_complete",
    "joint_calibration_inputs_available",
    "least_squares_monte_carlo_only_with_validated_early_exercise_policy",
    "matching_lognormal_volatility_convention",
    "matching_normal_volatility_convention",
    "method_covers_contract_exercise_style",
    "method_state_dimension_and_exercise_compatible",
    "monte_carlo_only_when_no_early_exercise",
    "multiple_risk_factors_required_by_contract",
    "no_path_or_early_exercise_feature",
    "one_european_vanilla_leg",
    "positive_forward_and_strike",
    "positive_price_domain",
    "positive_spot_and_strike",
    "positive_spot_domain",
    "sourced_carry_and_basis",
    "surface_calibration_and_extrapolation_checked",
    "surface_extrapolation_policy_explicit",
)


CONDITION_REGISTRY = {name: _IMPLEMENTED.get(name) for name in _CONDITION_IDS}


def check_route_conditions(route: Mapping, proposal: Mapping,
                           terms: Sequence[Mapping],
                           input_bundle: Mapping | None = None) -> GateDecision:
    """Evaluate code-backed predicates and name every unresolved condition."""
    route, proposal = _record(route), _record(proposal)
    if not isinstance(terms, (list, tuple)):
        return GateDecision((GateIssue("APPLICABILITY_CHECK_UNAVAILABLE", "terms"),))
    terms = tuple(_record(term) for term in terms)
    input_bundle = _record(input_bundle)
    if (input_bundle.get("kind") != "DerivativeInputBundle" or
            input_bundle.get("producer_node") != "RISKCASE"):
        return GateDecision((GateIssue("APPLICABILITY_CHECK_UNAVAILABLE", "input_bundle"),))
    term_ids = proposal.get("term_ids")
    if (not isinstance(term_ids, list) or not term_ids or
            term_ids != [term.get("term_id") for term in terms]):
        return GateDecision((GateIssue("APPLICABILITY_CHECK_UNAVAILABLE", "term_ids"),))
    source_terms = {(item.get("term_id"), item.get("term_version")): item
                    for item in input_bundle.get("terms_catalog", [])
                    if isinstance(item, Mapping) and _id(item.get("term_id")) and
                    _id(item.get("term_version"))} if isinstance(input_bundle.get("terms_catalog"), list) else {}
    sources, permissions = _source_indexes(input_bundle)
    if not terms or any(
        not _id(term.get("term_id")) or not _id(term.get("term_version")) or
        source_terms.get((term.get("term_id"), term.get("term_version"))) != term or
        not _source_allowed(term.get("source_ref"), term.get("permission_ref"),
                            sources, permissions, "internal_calculation")
        for term in terms
    ):
        return GateDecision((GateIssue("APPLICABILITY_CHECK_UNAVAILABLE", "terms.source_refs"),))
    issues: list[GateIssue] = []
    conditions = route.get("conditions")
    if not isinstance(conditions, list) or not conditions:
        return GateDecision((GateIssue("APPLICABILITY_CHECK_UNAVAILABLE", "conditions"),))
    for name in conditions:
        if not isinstance(name, str) or name not in CONDITION_REGISTRY:
            issues.append(GateIssue("APPLICABILITY_CHECK_UNAVAILABLE", "conditions.unknown"))
            continue
        evaluator = CONDITION_REGISTRY[name]
        if evaluator is None:
            issues.append(GateIssue("APPLICABILITY_CHECK_UNAVAILABLE", "conditions." + name))
            continue
        outcome = evaluator(terms, proposal, input_bundle)
        if outcome is None:
            issues.append(GateIssue("APPLICABILITY_CHECK_UNAVAILABLE", "conditions." + name))
        elif not outcome:
            issues.append(GateIssue("UNSUPPORTED_FEATURE_COMBINATION", "conditions." + name))
    return GateDecision(tuple(issues))


def make_condition_checker(input_bundle: Mapping, terms: Sequence[Mapping]):
    """Bind already verified RiskCase terms for ``validate_model_proposal``."""
    frozen_terms = tuple(_record(term) for term in terms) if isinstance(terms, (list, tuple)) else ()
    frozen_input = _record(input_bundle)

    def check(route: dict, proposal: Mapping) -> GateDecision:
        return check_route_conditions(route, proposal, frozen_terms, frozen_input)

    return check
