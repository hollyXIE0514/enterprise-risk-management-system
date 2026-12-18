"""Compare test cash flows on one frozen scenario set; guard LLM selection."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from .simulation_assumptions import FrozenSimulationInput
from .simulation_candidates import CandidateDecision
from .simulation_american_call import SimulationOptionValue
from .simulation_collar import SimulationCollarValue
from .simulation_path_options import PATH_OPTION_PRODUCTS, SimulationPathOptionValue


@dataclass(frozen=True)
class EvaluationSet:
    baseline: Mapping
    candidates: Mapping
    input_hash: str
    scenario_set_hash: str
    classification: str = 'SYNTHETIC_TEST_ONLY'
    candidate_terms: Mapping = field(default_factory=dict)
    hard_scenario_ids: tuple[str, ...] = ()
    baseline_components: Mapping = field(default_factory=dict)


@dataclass(frozen=True)
class SelectionDecision:
    accepted: bool
    candidate_id: str | None
    issues: tuple[str, ...]
    reason: str | None
    comparison_mode: str | None = None
    cited_metrics: Mapping = field(default_factory=dict)


def long_call_funding_cost(premium: float, discount_factor: float) -> float:
    return premium * -math.log(discount_factor)


def batch_cashflow_components(assumptions: Mapping, price: float, entry_price: float,
                              fixed_price: float, sale_base: float, inventory_book_cost: float, *,
                              futures_price: float | None = None) -> dict[str, float]:
    """Signed cash-flow basis for the synthetic batch at its fixing price."""
    a = assumptions
    hedge_price = price if futures_price is None else futures_price
    return {
        'purchase': -((a['purchase_tonnes'] - a['fixed_purchase_tonnes']) * price
                      + a['fixed_purchase_tonnes'] * fixed_price),
        'sales': a['sale_tonnes'] * (sale_base + a['sale_pass_through'] * price),
        'existing_protection': a['existing_future_tonnes'] * (hedge_price - entry_price),
        'inventory_book_cost': -inventory_book_cost,
    }


def evaluate_candidates(frozen: FrozenSimulationInput, decisions: Sequence[CandidateDecision],
                        values: Sequence[SimulationOptionValue | SimulationCollarValue | SimulationPathOptionValue],
                        scenarios: Sequence[Mapping], *, hard_scenario_ids: Sequence[str] | None = None) -> EvaluationSet:
    a = frozen.assumptions
    quotes = {q['quote_id']: q['fields']['price_or_volatility']['value']
              for s in frozen.fixture['input_bundle']['market_snapshots'] for q in s['quotes']}
    base_price = float(quotes['SYN_FUTURE_PRICE'])
    fixed_price = frozen.fixture['input_bundle']['exposure_inputs'][0]['business_legs'][0]['fields']['fixed_purchase_price']['value']
    sale_base = frozen.fixture['input_bundle']['exposure_inputs'][0]['business_legs'][1]['fields']['price_formula']['value']['expression']['args'][0]['value']
    ledger = frozen.fixture['enterprise_test_ledger']
    inventory_book_cost = ledger['inventory_consumed_tonnes'] * ledger['inventory_book_cost_cny_per_tonne']
    scenario_ids = [s['scenario_id'] for s in scenarios]
    if len(scenario_ids) != len(set(scenario_ids)) or not scenario_ids:
        raise ValueError('scenarios must have unique IDs')
    hard_ids = set(scenario_ids if hard_scenario_ids is None else hard_scenario_ids)
    if (not hard_ids or not hard_ids <= set(scenario_ids)
            or (hard_scenario_ids is not None and len(hard_ids) != len(hard_scenario_ids))):
        raise ValueError('hard scenario IDs must be unique and present in the scenario set')
    baseline = {}
    baseline_components = {}
    for scenario in scenarios:
        p = scenario['future_cny_per_tonne']
        sid = scenario['scenario_id']
        if not _positive_price(p):
            raise ValueError('invalid scenario price')
        enterprise_price = scenario.get('enterprise_fixing_cny_per_tonne', p if sid in hard_ids else None)
        if not _positive_price(enterprise_price):
            raise ValueError('invalid or missing enterprise fixing price')
        futures_path = scenario.get('future_path_cny_per_tonne')
        if sid not in hard_ids and not _path_matches(futures_path, p):
            raise ValueError('invalid probabilistic futures path')
        if 'enterprise_path_cny_per_tonne' in scenario:
            enterprise_path = scenario['enterprise_path_cny_per_tonne']
            if (not _path_matches(enterprise_path, enterprise_price) or not _path_matches(futures_path, p)
                    or len(enterprise_path) != len(futures_path)):
                raise ValueError('enterprise path must align with futures path and its fixing price')
        amounts = batch_cashflow_components(a, enterprise_price, base_price, fixed_price, sale_base,
                                           inventory_book_cost, futures_price=p)
        baseline_components[sid] = amounts
        baseline[sid] = math.fsum(amounts.values())
    value_by_id = {v.candidate_id: v for v in values}
    path_set = frozen.fixture.get('simulation_path_option_quotes')
    listed = path_set.get('quotes') if isinstance(path_set, Mapping) else None
    path_quotes = {q['quote_id']: q for q in listed if isinstance(q, Mapping)
                   and isinstance(q.get('quote_id'), str)} if isinstance(listed, list) else {}
    result = {}
    funding_rate_period = -math.log(float(quotes['SYN_DISCOUNT_FACTOR']))
    for d in decisions:
        if d.input_hash != frozen.input_hash or d.generation_id != frozen.generation_id:
            raise ValueError('candidate generation mismatch')
        if d.candidate_id in result:
            raise ValueError('duplicate candidate ID')
        if not d.accepted:
            result[d.candidate_id] = {'eligible': False, 'issues': list(d.issues)}
            continue
        qty = d.terms['quantity_tonnes']
        if d.product == 'AMERICAN_CALL':
            option_quotes = {q['quote_id']: q for q in frozen.fixture['simulation_option_quotes']['quotes']}
            fee = float(option_quotes[d.terms['premium_quote_id']]['option_fee_cny_per_lot']) * qty
        elif d.product == 'OTC_COLLAR':
            collar_quotes = {q['quote_id']: q for q in frozen.fixture['simulation_collar_quotes']['quotes']}
            fee = qty * sum(float(collar_quotes[d.terms[key]]['fee_cny_per_tonne'])
                            for key in ('call_quote_id', 'put_quote_id'))
        elif d.product in PATH_OPTION_PRODUCTS:
            fee = float(path_quotes[d.terms['premium_quote_id']]['option_fee_cny_per_lot']) * qty
        else:
            fee = float(quotes['SYN_FEE_PER_LOT']) * qty
        v = value_by_id.get(d.candidate_id)
        if d.product in PATH_OPTION_PRODUCTS | {'AMERICAN_CALL', 'OTC_COLLAR'} and (
                v is None or v.status != 'TEST_CHECKED' or v.input_hash != frozen.input_hash):
            result[d.candidate_id] = {'eligible': False, 'issues': ['option_valuation_not_checked']}
            continue
        flows, metrics = {}, {}
        for scenario in scenarios:
            sid = scenario['scenario_id']
            p = scenario['future_cny_per_tonne']
            if d.product == 'FUTURE':
                derivative = qty * (p - base_price)
                premium = funding = 0.0
                margin = qty * base_price * float(quotes['SYN_MARGIN_RATE'])
                path = scenario.get('future_path_cny_per_tonne', [base_price, p])
                if not isinstance(path, (list, tuple)) or not path or any(
                        type(x) not in (int, float) or not math.isfinite(x) or x <= 0 for x in path):
                    raise ValueError('invalid frozen price path')
                liquidity_peak = margin + max(0, qty * (base_price - min(path))) + fee
            elif d.product == 'OTC_COLLAR':
                derivative = v.scenario_cashflows[sid]['net_derivative_pnl_cny']
                premium = v.premium_paid_cny
                addendum = frozen.fixture['simulation_collar_quotes']
                initial = qty * float(addendum['collateral_rule']['initial_cny_per_tonne'])
                path = scenario.get('future_path_cny_per_tonne', [base_price, p])
                if not isinstance(path, (list, tuple)) or not path or any(
                        type(x) not in (int, float) or not math.isfinite(x) or x <= 0 for x in path):
                    raise ValueError('invalid frozen price path')
                put_strike = d.terms['put_strike_cny_per_tonne']
                margin = max(initial, qty * max(put_strike - min(path), 0))
                funding = (premium + initial) * funding_rate_period
                liquidity_peak = premium + fee + funding + margin
            else:
                derivative = v.scenario_cashflows[sid]['net_derivative_pnl_cny']
                premium = v.premium_paid_cny
                funding = long_call_funding_cost(premium, float(quotes['SYN_DISCOUNT_FACTOR']))
                margin = 0.0
                liquidity_peak = premium + fee + funding
            cash = baseline[sid] + derivative - fee - funding
            flows[sid] = {'enterprise_cashflow_cny': cash,
                          'incremental_derivative_pnl_cny': derivative,
                          'premium_paid_cny': premium, 'fee_cny': fee,
                          'funding_cost_cny': funding,
                          'margin_collateral_cny': margin,
                          'peak_liquidity_cny': liquidity_peak}
            if d.product in PATH_OPTION_PRODUCTS:
                flows[sid]['path_state'] = v.scenario_cashflows[sid]['path_state']
            metrics[f'{sid}.enterprise_cashflow_cny'] = cash
            metrics[f'{sid}.peak_liquidity_cny'] = liquidity_peak
        eligible = all(flows[sid]['peak_liquidity_cny'] <= a['liquidity_budget_cny'] for sid in hard_ids)
        result[d.candidate_id] = {'eligible': eligible,
                                  'issues': [] if eligible else ['liquidity_budget_exceeded'],
                                  'product': d.product, 'scenarios': flows, 'metrics': metrics}
    scenario_hash = hashlib.sha256(json.dumps(scenarios, sort_keys=True,
                                               ensure_ascii=False).encode('utf-8')).hexdigest()
    return EvaluationSet(baseline, result, frozen.input_hash, scenario_hash,
                         candidate_terms={d.candidate_id: dict(d.terms) for d in decisions},
                         hard_scenario_ids=tuple(sid for sid in scenario_ids if sid in hard_ids),
                         baseline_components=baseline_components)


def _positive_price(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _path_matches(path: object, terminal: float) -> bool:
    return (isinstance(path, (list, tuple)) and len(path) > 0 and path[-1] == terminal
            and all(_positive_price(step) for step in path))


def check_llm_selection(raw: Mapping, evaluations: EvaluationSet) -> SelectionDecision:
    issues = []
    if not isinstance(raw, Mapping):
        return SelectionDecision(False, None, ('selection_not_object',), None)
    cid = raw.get('candidate_id')
    chosen = evaluations.candidates.get(cid)
    baseline_selected = cid == 'BASELINE'
    if not baseline_selected and (not chosen or not chosen['eligible']):
        issues.append('candidate_not_eligible')
    if raw.get('input_hash') != evaluations.input_hash:
        issues.append('stale_input_hash')
    if raw.get('scenario_set_hash') != evaluations.scenario_set_hash:
        issues.append('stale_scenario_set_hash')
    citations = raw.get('cited_metrics')
    peer_ids = [k for k, v in evaluations.candidates.items() if v['eligible'] and k != cid]
    comparison_mode = ('BASELINE_SELECTED' if baseline_selected else
                       'PEER_DERIVATIVE' if peer_ids else 'BASELINE_COMPARISON')
    required_peers = peer_ids or ['BASELINE']
    if not isinstance(citations, Mapping) or not citations or cid not in citations or not any(p in citations for p in required_peers):
        issues.append('metrics_not_cited')
    else:
        for item_id, cited in citations.items():
            if item_id == 'BASELINE':
                metrics = {f'{sid}.enterprise_cashflow_cny': value
                           for sid, value in evaluations.baseline.items()}
            else:
                item = evaluations.candidates.get(item_id)
                metrics = item['metrics'] if item and item['eligible'] else None
            if metrics is None or not isinstance(cited, Mapping) or not cited:
                issues.append(f'invalid_metric_reference:{item_id}')
                continue
            for key, number in cited.items():
                expected = metrics.get(key)
                if expected is None or type(number) not in (int, float) or not math.isclose(number, expected, abs_tol=1e-6):
                    issues.append(f'invented_metric:{item_id}.{key}')
    if not isinstance(raw.get('tradeoff'), str) or len(raw['tradeoff'].strip()) < 12:
        issues.append('tradeoff_missing')
    if set(raw) - {'candidate_id', 'input_hash', 'scenario_set_hash', 'cited_metrics', 'tradeoff'}:
        issues.append('unexpected_result_field')
    recorded = ({key: dict(value) for key, value in citations.items()
                 if isinstance(value, Mapping)} if isinstance(citations, Mapping) else {})
    return SelectionDecision(not issues, cid, tuple(issues), raw.get('tradeoff'),
                             comparison_mode, recorded)
