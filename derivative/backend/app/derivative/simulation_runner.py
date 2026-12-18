"""Orchestrate one test generation without file or network side effects."""

from __future__ import annotations

from collections.abc import Mapping
import copy
from dataclasses import dataclass
from typing import Callable

from .simulation_assumptions import freeze_assumptions, assess_simulation_exposure, FrozenSimulationInput, _digest
from .simulation_llm import SimulationLlmPort, request_stage
from .simulation_candidates import (check_candidate_terms, collar_addendum_issue,
                                    collar_max_quantity, CandidateDecision)
from .simulation_american_call import value_american_call, SimulationOptionValue
from .simulation_collar import value_collar, SimulationCollarValue
from .simulation_evaluation import evaluate_candidates, check_llm_selection, EvaluationSet, SelectionDecision


@dataclass(frozen=True)
class SimulationRunRecord:
    status: str
    frozen: FrozenSimulationInput
    exposure: Mapping
    decisions: tuple[CandidateDecision, ...]
    option_value: SimulationOptionValue | None
    option_values: tuple[SimulationOptionValue | SimulationCollarValue, ...]
    evaluations: EvaluationSet
    selection: SelectionDecision | None
    issues: tuple[str, ...]
    llm_response_ids: Mapping
    llm_model: str | None


def _structurally_comparable_proposal(decision: CandidateDecision) -> bool:
    """A budget-only rejection still documents a real alternative; bad terms do not."""
    return decision.accepted or bool(decision.issues) and set(decision.issues) <= {
        'margin_budget_exceeded', 'premium_budget_exceeded'}


def run_simulation(port: SimulationLlmPort, fixture: Mapping, *,
                   progress: Callable[[str, str, str | None], None] | None = None) -> SimulationRunRecord:
    def emit(stage: str, status: str, detail: str | None = None) -> None:
        if progress is not None:
            progress(stage, status, detail)

    emit('ASSUMPTIONS', 'START')
    public = fixture.get('public_background', {})
    assumption_payload = {
        'public_background': public, 'classification': 'SYNTHETIC_TEST_ONLY',
        'required_fields': ['purchase_tonnes', 'fixed_purchase_tonnes', 'sale_tonnes',
                            'sale_pass_through', 'existing_future_tonnes',
                            'premium_budget_cny', 'liquidity_budget_cny', 'unit', 'objective'],
        'instruction': 'Propose private enterprise assumptions as hypotheses only.'}
    response_ids = {}
    for revision in range(2):
        try:
            assumptions = request_stage(port, 'ASSUMPTIONS', assumption_payload, max_revisions=0)
            response_ids['ASSUMPTIONS'] = getattr(port, 'last_response_id', None) or 'scripted-response'
            frozen = freeze_assumptions(assumptions['assumptions'], fixture,
                                        prompt_version='simulation-v1',
                                        response_id=response_ids['ASSUMPTIONS'])
            break
        except ValueError as error:
            if revision:
                raise ValueError('assumption validation failed after one revision') from error
            assumption_payload = {**assumption_payload, 'validation_issues': [str(error)]}
    emit('ASSUMPTIONS', 'DONE')
    emit('EXPOSURE', 'START')
    exposure = assess_simulation_exposure(frozen)
    emit('EXPOSURE', 'DONE')
    quotes = {q['quote_id']: q['fields']['price_or_volatility']['value']
              for s in fixture['input_bundle']['market_snapshots'] for q in s['quotes']}
    option_quotes = [{k: q[k] for k in ('quote_id', 'product', 'contract_month',
                     'strike_cny_per_tonne', 'exercise_style', 'premium_cny_per_tonne',
                     'option_fee_cny_per_lot', 'quoted_quantity_tonnes')}
                     for q in fixture['simulation_option_quotes']['quotes']]
    collar_data = fixture.get('simulation_collar_quotes')
    if collar_data:
        issue = collar_addendum_issue(fixture)
        if issue:
            raise ValueError(issue)
    collar_quotes = ({'quote_pair_id': collar_data['quote_pair_id'],
                      'quotes': copy.deepcopy(collar_data['quotes']),
                      'collateral_rule': copy.deepcopy(collar_data['collateral_rule'])}
                     if collar_data else None)
    candidate_payload = {
        'assumptions': dict(frozen.assumptions), 'input_hash': frozen.input_hash,
        'residual_tonnes': exposure['residual_tonnes'],
        'synthetic_quote_ids_and_values': quotes,
        'synthetic_option_quotes': option_quotes,
        'allowed_products': ['FUTURE', 'AMERICAN_CALL'] + (['OTC_COLLAR'] if collar_data else []),
        'contract_month': '2030-07',
        'instruction': ('Propose at least two different contracts, including one American call' +
                        (' and one OTC collar' if collar_data else '') + '. No result numbers.')}
    if collar_quotes:
        candidate_payload['synthetic_collar_quotes'] = collar_quotes
        candidate_payload['collar_max_quantity_tonnes'] = collar_max_quantity(frozen, fixture)
    decisions = ()
    emit('CANDIDATES', 'START')
    for revision in range(2):
        try:
            proposed = request_stage(port, 'CANDIDATES', candidate_payload, max_revisions=0)
        except ValueError as error:
            if revision:
                raise ValueError('candidate proposal failed after one revision') from error
            candidate_payload = {**candidate_payload, 'validation_issues': ['candidate_response_shape_or_result_field']}
            continue
        response_ids['CANDIDATES'] = getattr(port, 'last_response_id', None) or 'scripted-response'
        if _digest(fixture) != frozen.market_hash:
            raise ValueError('frozen market or scenario bundle changed during proposal')
        decisions = tuple(check_candidate_terms(raw, frozen, fixture) for raw in proposed['candidates'])
        accepted_terms = {(d.product, d.terms.get('quantity_tonnes'), d.terms.get('strike_cny_per_tonne'),
                           d.terms.get('call_strike_cny_per_tonne'), d.terms.get('put_strike_cny_per_tonne'))
                          for d in decisions if _structurally_comparable_proposal(d)}
        if (len(accepted_terms) >= 2 and
                any(d.accepted and d.product == 'AMERICAN_CALL' for d in decisions) and
                (not collar_data or any(d.accepted and d.product == 'OTC_COLLAR' for d in decisions))):
            break
        candidate_payload = {**candidate_payload, 'validation_issues':
                             [f'{d.candidate_id}:{issue}' for d in decisions for issue in d.issues] +
                             ['need_two_distinct_eligible_terms_including_option' +
                              ('_and_collar' if collar_data else '')]}
    emit('CANDIDATES', 'DONE', f'收到 {len(decisions)} 个合约提案')
    scenarios = [{'scenario_id': s['scenario_id'], 'future_cny_per_tonne': s['future_cny_per_tonne'],
                  'future_path_cny_per_tonne': s['future_path_cny_per_tonne']}
                 for s in fixture['scenario_set']['scenarios']]
    emit('PRICING', 'START')
    option_values = tuple(value_american_call(d, fixture, scenarios) if d.product == 'AMERICAN_CALL'
                          else value_collar(d, fixture, scenarios) for d in decisions
                          if d.product in ('AMERICAN_CALL', 'OTC_COLLAR') and d.accepted)
    emit('PRICING', 'DONE' if any(v.status == 'TEST_CHECKED' for v in option_values) else 'STOPPED')
    option_value = next((v for v in option_values if isinstance(v, SimulationOptionValue)), None)
    emit('EVALUATION', 'START')
    evaluations = evaluate_candidates(frozen, decisions, option_values, scenarios)
    emit('EVALUATION', 'DONE')
    issues = []
    proposed_economic_terms = {(d.product, d.terms.get('quantity_tonnes'),
                                d.terms.get('strike_cny_per_tonne'),
                                d.terms.get('call_strike_cny_per_tonne'),
                                d.terms.get('put_strike_cny_per_tonne')) for d in decisions
                               if _structurally_comparable_proposal(d)}
    if len(proposed_economic_terms) < 2:
        issues.append('two_economically_different_candidates_required')
    if not any(v.status == 'TEST_CHECKED' for v in option_values):
        issues.append('checked_option_required')
    if collar_data and not any(isinstance(v, SimulationCollarValue) and v.status == 'TEST_CHECKED'
                               for v in option_values):
        issues.append('checked_collar_required')
    eligible = {cid: x for cid, x in evaluations.candidates.items() if x['eligible']}
    selection = None
    if eligible:
        emit('SELECTION', 'START')
        selection_payload = {
            'input_hash': frozen.input_hash, 'scenario_set_hash': evaluations.scenario_set_hash,
            'objective': frozen.assumptions['objective'],
            'baseline': copy.deepcopy(evaluations.baseline),
            'baseline_metrics': {f'{sid}.enterprise_cashflow_cny': value
                                 for sid, value in evaluations.baseline.items()},
            'evaluations': {'candidates': copy.deepcopy(eligible)},
            'excluded_candidates': {cid: item['issues'] for cid, item in evaluations.candidates.items()
                                    if not item['eligible']},
            'instruction': ('Choose an eligible derivative ID or BASELINE. If only one derivative is eligible, cite its '
                            'exact metrics and BASELINE metrics. If multiple derivatives are eligible, cite the '
                            'chosen candidate and at least one other eligible derivative with exact code metrics. '
                            'If BASELINE is chosen, cite BASELINE and an eligible derivative. Explain premium/risk tradeoff and '
                            'why excluded contracts are infeasible. Do not invent result numbers.')}
        for revision in range(2):
            try:
                choice = request_stage(port, 'SELECTION', selection_payload, max_revisions=0)
                response_ids['SELECTION'] = getattr(port, 'last_response_id', None) or 'scripted-response'
                selection = check_llm_selection(choice, evaluations)
                if selection.accepted:
                    break
                rejection = list(selection.issues)
            except ValueError:
                rejection = ['selection_response_shape_or_result_field']
            selection_payload = {**selection_payload, 'validation_issues': rejection}
        if selection is None:
            issues.append('selection_response_invalid')
        if selection is not None and not selection.accepted:
            issues.extend(selection.issues)
        emit('SELECTION', 'DONE' if selection and selection.accepted else 'STOPPED')
    else:
        issues.append('no_eligible_candidate' if not eligible else 'no_valid_comparison_peer')
        emit('SELECTION', 'STOPPED')
    return SimulationRunRecord('TEST_COMPLETE' if not issues else 'SUSPENDED', frozen, exposure,
                               decisions, option_value, option_values, evaluations, selection, tuple(issues),
                               response_ids, getattr(port, 'model', None))
