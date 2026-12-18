"""Serialise test evidence without promoting it to a production ModelRun."""

from __future__ import annotations

from dataclasses import asdict
from collections.abc import Mapping

from .simulation_runner import SimulationRunRecord


def _collar_test_draft(run: SimulationRunRecord, decision, evaluation: Mapping) -> Mapping:
    terms = decision.terms
    addendum = run.frozen.fixture['simulation_collar_quotes']
    quotes = {q['quote_id']: q for q in addendum['quotes']}
    legs = []
    for position, right, ref_key, strike_key in (
            ('LONG', 'CALL', 'call_quote_id', 'call_strike_cny_per_tonne'),
            ('SHORT', 'PUT', 'put_quote_id', 'put_strike_cny_per_tonne')):
        quote = quotes[terms[ref_key]]
        legs.append({'product': 'EUROPEAN_OPTION', 'venue_type': 'OTC',
                     'position_side': position, 'option_type': right,
                     'quantity_tonnes': terms['quantity_tonnes'],
                     'quote_id': terms[ref_key],
                     'strike_cny_per_tonne': terms[strike_key],
                     'expiry': addendum['expiry'], 'exercise_style': 'EUROPEAN',
                     'settlement_rule': addendum['settlement_rule'],
                     'premium_cny_per_tonne': quote['premium_cny_per_tonne'],
                     'fee_cny_per_tonne': quote['fee_cny_per_tonne'],
                     'quote_status': 'SYNTHETIC_TEST_ONLY'})
    first_scenario = next(iter(evaluation['scenarios'].values()))
    return {'status': 'TEST_DRAFT_ONLY', 'input_hash': run.frozen.input_hash,
            'generation_id': run.frozen.generation_id,
            'candidate_id': decision.candidate_id,
            'eligible': evaluation['eligible'], 'issues': list(evaluation['issues']),
            'quote_pair_id': addendum['quote_pair_id'], 'legs': legs,
            'net_premium_paid_cny': first_scenario['premium_paid_cny'],
            'collateral_rule': dict(addendum['collateral_rule']),
            'not_executable': True,
            'limitations': ['invented OTC quotes and collateral; counterparty, credit, legal and simultaneous execution unverified']}


def build_test_output(run: SimulationRunRecord) -> Mapping:
    selected = run.selection.candidate_id if run.selection and run.selection.accepted else None
    decision = next((d for d in run.decisions if d.candidate_id == selected), None)
    checked_values = {v.candidate_id for v in run.option_values if v.status == 'TEST_CHECKED'}
    collar_drafts = [_collar_test_draft(run, d, run.evaluations.candidates[d.candidate_id])
                     for d in run.decisions if d.product == 'OTC_COLLAR' and d.accepted and
                     d.candidate_id in checked_values and
                     run.evaluations.candidates[d.candidate_id].get('scenarios')]
    draft = None
    if decision:
        terms = decision.terms
        evaluation = run.evaluations.candidates[selected]
        first_scenario = next(iter(evaluation['scenarios'].values()))
        if decision.product == 'OTC_COLLAR':
            draft = next(item for item in collar_drafts if item['candidate_id'] == selected)
        elif decision.product == 'AMERICAN_CALL':
            quotes = {q['quote_id']: q for q in run.frozen.fixture['simulation_option_quotes']['quotes']}
            quote = quotes[terms['premium_quote_id']]
            expiry = quote['expiry']
            rule = quote['rule_reference']
            resulting = 'LONG_FUTURE_THEN_IMMEDIATE_OFFSET_IF_ITM'
            settlement = 'HOLD_TO_EXPIRY_EXERCISE_IF_ITM'
        else:
            expiry = '2030-07-01'
            rule = 'SYN_NEW_FUTURE_001:synthetic_fixture_only'
            resulting = 'NONE'
            settlement = 'FUTURE_DAILY_MARGIN_AND_EXPIRY_OFFSET_TEST_ASSUMPTION'
        if decision.product != 'OTC_COLLAR':
            leg = {**terms, 'expiry': expiry, 'resulting_position': resulting,
                   'settlement_rule': settlement,
                   'premium_paid_cny': first_scenario['premium_paid_cny'],
                   'fee_cny': first_scenario['fee_cny'],
                   'rule_reference': rule,
                   'quote_status': 'SYNTHETIC_TEST_ONLY'}
            draft = {'status': 'TEST_DRAFT_ONLY', 'input_hash': run.frozen.input_hash,
                     'generation_id': run.frozen.generation_id,
                     'legs': [leg],
                     'not_executable': True,
                     'limitations': ['synthetic 2030 contract; listing, liquidity and legal review unverified']}
    return {'kind': 'DerivativeSimulationRunRecord',
            'classification': 'SYNTHETIC_TEST_ONLY', 'status': run.status,
            'generation_id': run.frozen.generation_id, 'input_hash': run.frozen.input_hash,
            'market_hash': run.frozen.market_hash,
            'llm_response_ids': dict(run.llm_response_ids), 'llm_model': run.llm_model,
            'assumptions': dict(run.frozen.assumptions),
            'assumption_provenance': dict(run.frozen.provenance),
            'exposure': dict(run.exposure),
            'candidates': [{'accepted': d.accepted, 'candidate_id': d.candidate_id,
                            'product': d.product, 'terms': dict(d.terms), 'issues': list(d.issues),
                            'input_hash': d.input_hash, 'generation_id': d.generation_id,
                            'market_hash': d.market_hash} for d in run.decisions],
            'option_value': asdict(run.option_value) if run.option_value else None,
            'option_values': [asdict(v) for v in run.option_values],
            'evaluations': asdict(run.evaluations),
            'selection': asdict(run.selection) if run.selection else None,
            'candidate_contract_drafts': collar_drafts,
            'test_contract_draft': draft, 'issues': list(run.issues),
            'formal_bundle': {'kind': 'DerivativesBundle', 'status': 'SUSPENDED',
                              'schema_validated': False, 'not_for_handoff': True,
                              'reason': 'production product/model routes remain PLANNED; test assumptions are not verified company records',
                              'generation_id': run.frozen.generation_id,
                              'classification': 'SYNTHETIC_TEST_ONLY'}}
