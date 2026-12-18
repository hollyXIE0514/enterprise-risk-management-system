"""Deterministic comparison of fixed-stress and modeled procurement risk."""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime
import math

from .enterprise_pnl import EnterprisePnl
from .market_risk_paths import GarchState, sample_aligned_shocks, simulate_garch
from .scenario_analysis import CandidateScenarioResult, ScenarioPnl, rank_extreme_loss
from .simulation_assumptions import FrozenSimulationInput, _digest
from .simulation_candidates import check_candidate_terms
from .simulation_evaluation import EvaluationSet, evaluate_candidates


TEST_ONLY = 'SYNTHETIC_TEST_ONLY'
COMPLEXITY = {'BASELINE': (0,), 'FUTURE': (1,), 'AMERICAN_CALL': (2,),
              'OTC_ASIAN_CALL': (3,), 'OTC_ASIAN_PUT': (3,),
              'OTC_BARRIER_CALL': (3,), 'OTC_BARRIER_PUT': (3,), 'OTC_COLLAR': (4,)}


@dataclass(frozen=True)
class PilotRiskProtocol:
    input_hash: str
    scenario_set_hash: str
    candidate_terms: Mapping
    hard_scenario_ids: tuple[str, ...]
    worst_group_ids: tuple[str, ...]
    model_scenario_ids: tuple[str, ...]
    budget_cny: float
    tolerance_cny: float


@dataclass(frozen=True)
class PilotRiskComparison:
    control_candidate_id: str
    model_candidate_id: str
    metrics: Mapping


def _valid_pilot_terms(key: str, terms: Mapping) -> bool:
    product = terms.get('product')
    if (product not in COMPLEXITY or product == 'BASELINE' or terms.get('candidate_id') != key
            or not terms.get('quote_id') or type(terms.get('quantity_tonnes')) is not int
            or terms['quantity_tonnes'] <= 0):
        return False
    if product == 'OTC_COLLAR':
        return bool(terms.get('call_quote_id') and terms.get('put_quote_id'))
    return product == 'FUTURE' or bool(terms.get('premium_quote_id'))


def compare_pilot_selection(evaluation: EvaluationSet, *, protocol: PilotRiskProtocol) -> PilotRiskComparison:
    """Apply both rules to the same checked candidates and their cash flows."""
    hard_ids = set(protocol.hard_scenario_ids)
    model_ids = set(protocol.model_scenario_ids)
    if (evaluation.classification != TEST_ONLY or evaluation.input_hash != protocol.input_hash
            or evaluation.scenario_set_hash != protocol.scenario_set_hash
            or set(evaluation.hard_scenario_ids) != hard_ids
            or len(hard_ids) != len(protocol.hard_scenario_ids) or not hard_ids
            or len(model_ids) != len(protocol.model_scenario_ids) or not model_ids
            or hard_ids & model_ids or set(evaluation.baseline) != hard_ids | model_ids):
        raise ValueError('pilot evaluation does not match the frozen scenarios')
    if (evaluation.candidate_terms != protocol.candidate_terms
            or set(evaluation.candidates) != set(protocol.candidate_terms)
            or 'BASELINE' in protocol.candidate_terms
            or not all(_valid_pilot_terms(key, terms) for key, terms in protocol.candidate_terms.items())):
        raise ValueError('pilot evaluation does not match the frozen candidates and quotes')
    if (not math.isfinite(protocol.budget_cny) or protocol.budget_cny < 0
            or not math.isfinite(protocol.tolerance_cny) or protocol.tolerance_cny < 0):
        raise ValueError('invalid pilot budget or tolerance')

    baseline = {sid: {'enterprise_cashflow_cny': cash, 'peak_liquidity_cny': 0.0}
                for sid, cash in evaluation.baseline.items()}
    rows = {'BASELINE': {'eligible': True, 'product': 'BASELINE', 'scenarios': baseline},
            **evaluation.candidates}
    checked = []
    metrics = {}
    sample_count = len(model_ids)
    tail_count = (sample_count + 19) // 20
    p95_index = (95 * sample_count + 99) // 100 - 1
    report_fields = ('enterprise_cashflow_cny', 'peak_liquidity_cny', 'incremental_derivative_pnl_cny',
                     'premium_paid_cny', 'fee_cny', 'funding_cost_cny', 'margin_collateral_cny', 'path_state')
    for key, row in rows.items():
        product = row.get('product')
        if product is None and not row['eligible']:
            product = protocol.candidate_terms[key]['product']
        if key != 'BASELINE' and product != protocol.candidate_terms[key]['product']:
            raise ValueError('pilot candidate product changed')
        flows = row.get('scenarios', {})
        if (row['eligible'] or flows) and set(flows) != hard_ids | model_ids:
            raise ValueError('pilot candidate is missing a scenario cash flow')
        metrics[key] = {'eligible': row['eligible'], 'issues': list(row.get('issues', ()))}
        if not flows:
            continue
        if any(not math.isfinite(flow['enterprise_cashflow_cny'])
               or not math.isfinite(flow['peak_liquidity_cny']) or flow['peak_liquidity_cny'] < 0
               for flow in flows.values()):
            raise ValueError('invalid risk cash flow or liquidity amount')
        reported = {sid: {field: flow[field] for field in report_fields if field in flow}
                    for sid, flow in flows.items()}
        model_cashflows = {sid: reported[sid] for sid in protocol.model_scenario_ids}
        overruns = sorted(max(0.0, -flow['enterprise_cashflow_cny'] - protocol.budget_cny)
                          for flow in model_cashflows.values())
        peaks = sorted(flow['peak_liquidity_cny'] for flow in model_cashflows.values())
        metrics[key].update(probability_budget_overrun=sum(value > 0 for value in overruns) / sample_count,
                            tail_mean_overrun_cny=math.fsum(overruns[-tail_count:]) / tail_count,
                            p95_peak_liquidity_cny=peaks[p95_index], model_cashflows=model_cashflows,
                            fixed_cashflows={sid: reported[sid] for sid in protocol.hard_scenario_ids})
        if row['eligible']:
            stress = tuple(_stress_pnl(sid, evaluation.baseline[sid], flows[sid]['enterprise_cashflow_cny'])
                           for sid in protocol.hard_scenario_ids)
            checked.append(CandidateScenarioResult(key, 'CHECKED', COMPLEXITY[product], stress))

    def rank(candidates):
        return rank_extreme_loss(candidates, protocol.hard_scenario_ids, protocol.worst_group_ids,
                                 protocol.tolerance_cny)

    control = rank(checked)
    for key, risk in control.metrics.items():
        metrics[key].update(stress_max_loss_cny=risk.maximum_loss,
                            stress_worst_group_mean_loss_cny=risk.worst_group_mean_loss)
    finalists = checked
    for field in ('tail_mean_overrun_cny', 'p95_peak_liquidity_cny'):
        best = min(metrics[row.candidate_id][field] for row in finalists)
        finalists = [row for row in finalists
                     if metrics[row.candidate_id][field] <= best + protocol.tolerance_cny]
    return PilotRiskComparison(control.selected_id, rank(finalists).selected_id, metrics)


def _stress_pnl(sid: str, baseline: float, adopted: float) -> ScenarioPnl:
    return ScenarioPnl(sid, 'STRESS', EnterprisePnl('CNY', {}, baseline, adopted, adopted - baseline))


def prepare_pilot_paths(batch: Mapping, fixture: Mapping, inputs: Mapping) -> tuple[list[str], list[dict]]:
    """Bind a test-only model input to the frozen batch before candidate evaluation."""
    if (not isinstance(inputs, Mapping) or inputs.get('classification') != TEST_ONLY
            or inputs.get('version') != '1' or inputs.get('batch_id') != batch['batch']['batch_id']):
        raise ValueError('expected a versioned synthetic model input for this batch')
    enterprise_basis = inputs.get('enterprise_price_basis')
    if not isinstance(enterprise_basis, str) or not enterprise_basis.strip():
        raise ValueError('the synthetic enterprise-price basis must be declared')
    spot, future = {}, {}
    as_of = datetime.fromisoformat(batch['as_of']).date()
    for row in inputs['aligned_test_shocks']:
        day = date.fromisoformat(row['date'])
        if day in spot or day >= as_of:
            raise ValueError('pilot residual dates must be unique and before batch as_of')
        spot[day] = row['enterprise']
        future[day] = row['futures']
    base = next(row for row in batch['scenario_inputs'] if row['scenario_id'] == 'BASE')
    dates = [step['date'] for step in base['exercise_price_path']]
    if dates[0] != as_of.isoformat():
        dates.insert(0, as_of.isoformat())
    quotes = {q['quote_id']: q['fields']['price_or_volatility']['value']
              for snapshot in fixture['input_bundle']['market_snapshots'] for q in snapshot['quotes']}
    pairs = sample_aligned_shocks(spot, future, path_count=inputs['path_count'],
                                  step_count=len(dates) - 1, seed=inputs['seed'])
    spot_state = GarchState(**inputs['enterprise_garch'])
    future_state = GarchState(**inputs['futures_garch'])
    paths = []
    for number, shocks in enumerate(pairs, 1):
        spot_shocks, future_shocks = zip(*shocks)
        spot_path = simulate_garch(inputs['enterprise_start_cny_per_tonne'], spot_state, spot_shocks)
        future_path = simulate_garch(quotes[batch['batch']['underlying_quote_id']], future_state, future_shocks)
        paths.append({'scenario_id': f'MODEL_{number:05d}', 'kind': 'MODEL',
                      'pricing_date': dates[-1], 'enterprise_fixing_cny_per_tonne': spot_path[-1],
                      'future_cny_per_tonne': future_path[-1], 'enterprise_path_cny_per_tonne': spot_path,
                      'future_path_cny_per_tonne': future_path})
    return dates, paths


def run_pilot_comparison(frozen: FrozenSimulationInput, fixture: Mapping, hard_scenarios: Sequence[Mapping],
                         catalog: Mapping, dates: list[str], model_paths: list[dict], inputs: Mapping, *,
                         option_pricers: Mapping) -> dict:
    """Use quote-checked terms for both rules, independently of LLM proposals."""
    scenarios = [*hard_scenarios, *model_paths]
    hard_ids = tuple(row['scenario_id'] for row in hard_scenarios)
    observation_dates = {day for entry in catalog.values() for offer in entry['offers']
                         for day in offer['terms'].get('observation_dates', ())}
    dated_positions = [(index, day) for index, day in enumerate(dates) if day in observation_dates]
    payoff_scenarios = [*hard_scenarios]
    for row in model_paths:
        prices = row['future_path_cny_per_tonne']
        payoff_scenarios.append({**row, 'exercise_price_path': [
            {'date': day, 'future_cny_per_tonne': prices[index]} for index, day in dated_positions]})
    decisions, values = [], []
    for product, entry in catalog.items():
        for offer in entry['offers']:
            cap = offer['max_quantity_tonnes']
            for quantity in sorted({cap // 2, cap} - {0}):
                candidate_id = f"{product}:{offer['offer_id']}:{quantity}"
                decision = check_candidate_terms({**offer['terms'], 'candidate_id': candidate_id,
                                                  'product': product, 'quantity_tonnes': quantity}, frozen, fixture)
                decisions.append(decision)
                if decision.accepted and product != 'FUTURE':
                    values.append(option_pricers[product](decision, fixture, payoff_scenarios))
    evaluation = evaluate_candidates(frozen, decisions, values, scenarios, hard_scenario_ids=hard_ids)
    protocol = PilotRiskProtocol(evaluation.input_hash, evaluation.scenario_set_hash,
                                 {row.candidate_id: dict(row.terms) for row in decisions}, hard_ids,
                                 tuple(sid for sid in hard_ids if sid != 'BASE'),
                                 tuple(row['scenario_id'] for row in model_paths), -evaluation.baseline['BASE'], .01)
    comparison = compare_pilot_selection(evaluation, protocol=protocol)
    batch = fixture['batch_example']['batch']
    return {'status': 'COMPLETE', 'classification': TEST_ONLY, 'model': 'GARCH_1_1_PAIRED_FHS',
            'model_input_hash': _digest(inputs), 'model_inputs': dict(inputs), 'dates': dates,
            'price_basis': {'fixed_stress': batch['pricing_basis'], 'model_enterprise': inputs['enterprise_price_basis'],
                            'model_futures': batch['underlying_quote_id']},
            'fixed_scenarios': list(hard_scenarios), 'model_paths': model_paths,
            'fixed_baseline_components': {sid: evaluation.baseline_components[sid] for sid in hard_ids},
            'model_baseline_components': {sid: evaluation.baseline_components[sid] for sid in protocol.model_scenario_ids},
            'scenario_set_hash': evaluation.scenario_set_hash, 'protocol': asdict(protocol),
            'candidate_terms': dict(protocol.candidate_terms), **asdict(comparison)}
