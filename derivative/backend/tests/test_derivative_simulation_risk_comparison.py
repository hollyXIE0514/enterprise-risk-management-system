from dataclasses import replace
from datetime import date
import json
import math
import runpy
import unittest
from unittest.mock import Mock

from backend.app.derivative.simulation_batch_agent import run_batch_agent
from backend.app.derivative.simulation_batch_example import prepare_batch_example
from backend.app.derivative.simulation_evaluation import EvaluationSet
from backend.app.derivative.simulation_risk_comparison import (
    PilotRiskProtocol, compare_pilot_selection, prepare_pilot_paths,
)
from backend.tests.test_derivative_batch_agent import ScriptedPort, inputs
from backend.tests.test_derivative_batch_example import DATA


class PilotInputLoadingTests(unittest.TestCase):
    def test_terminal_loads_legacy_business_quotes_and_pilot_on_2026_calendar(self):
        cli = runpy.run_path(str(DATA / 'run_batch_example.py'), run_name='test_import')
        base = cli['read_dated_fixture'](DATA / '单企业业务基线.json')
        spec = cli['read_dated_fixture'](DATA / '单批看涨示例输入_v1.json')
        pilot, issue = cli['read_market_risk_inputs'](DATA / 'lithium_carbonate_market_risk_pilot_v1.json')
        self.assertIsNone(issue)
        _, fixture, result = prepare_batch_example(base, spec)
        self.assertEqual(result['as_of'], '2026-01-06T09:00:00+08:00')
        self.assertEqual(result['batch']['pricing_date'], '2026-06-12')
        self.assertEqual(result['exposure']['residual_tonnes'], 250)
        self.assertEqual(result['option_quote']['expiry'], '2026-06-12')
        self.assertEqual(result['option_quote']['contract_month'], '2026-07')
        self.assertIn('20260612', spec['path_option_quote_set']['quotes'][0]['quote_id'])
        dates, paths = prepare_pilot_paths(result, fixture, dict(pilot, path_count=1))
        self.assertEqual(len(paths), 1)
        self.assertEqual((dates[0], dates[-1]), ('2026-01-06', '2026-06-12'))
        self.assertTrue(all(date.fromisoformat(row['date']).year <= 2026 for row in pilot['aligned_test_shocks']))
        execution = run_batch_agent(ScriptedPort(selected='OTC_ASIAN_CALL'), base, spec,
                                    market_risk_inputs=dict(pilot, path_count=4))
        self.assertEqual(set(execution['available_products']), {
            'FUTURE', 'AMERICAN_CALL', 'OTC_COLLAR', 'OTC_ASIAN_CALL', 'OTC_ASIAN_PUT',
            'OTC_BARRIER_CALL', 'OTC_BARRIER_PUT'})
        self.assertEqual(execution['status'], 'EXAMPLE_COMPLETE')
        self.assertEqual(execution['market_risk_pilot']['status'], 'COMPLETE')
        self.assertEqual(execution['contract']['expiry'], '2026-06-12')

    def test_invalid_optional_config_explains_pilot_suspension(self):
        cli = runpy.run_path(str(DATA / 'run_batch_example.py'), run_name='test_import')
        load = cli['read_market_risk_inputs']
        for raw in ('null', '['):
            with self.subTest(raw=raw):
                path = Mock()
                path.read_text.return_value = raw
                inputs, issue = load(path)
                self.assertIsNone(inputs)
                self.assertTrue(issue)
        missing = Mock()
        missing.read_text.side_effect = FileNotFoundError
        inputs, issue = load(missing)
        self.assertIsNone(inputs)
        self.assertIn('FileNotFoundError', issue)


class PilotRiskComparisonTests(unittest.TestCase):
    def setUp(self):
        self.ids = ('BASE', 'STRESS', 'M1', 'M2')
        self.terms = {
            'FUTURE:25': {'candidate_id': 'FUTURE:25', 'product': 'FUTURE', 'quote_id': 'F', 'quantity_tonnes': 25},
            'CALL:100': {'candidate_id': 'CALL:100', 'product': 'AMERICAN_CALL', 'quote_id': 'F',
                         'premium_quote_id': 'C', 'quantity_tonnes': 100},
        }
        candidates = {}
        for key, costs, funding in (('FUTURE:25', (100, 120, 180, 100), (50, 90, 210, 70)),
                                    ('CALL:100', (110, 130, 135, 110), (60, 60, 60, 60))):
            candidates[key] = {
                'eligible': True, 'product': self.terms[key]['product'], 'issues': [],
                'scenarios': {sid: {'enterprise_cashflow_cny': -cost, 'peak_liquidity_cny': peak}
                              for sid, cost, peak in zip(self.ids, costs, funding)},
            }
        self.evaluation = EvaluationSet(dict.fromkeys(self.ids, -200), candidates, 'input', 'scenarios',
                                        candidate_terms=self.terms, hard_scenario_ids=('BASE', 'STRESS'))
        self.protocol = PilotRiskProtocol('input', 'scenarios', self.terms, ('BASE', 'STRESS'),
                                         ('STRESS',), ('M1', 'M2'), 100, .01)

    def test_model_can_change_choice_with_same_eligible_candidates(self):
        report = compare_pilot_selection(self.evaluation, protocol=self.protocol)
        self.assertEqual(report.control_candidate_id, 'FUTURE:25')
        self.assertEqual(report.model_candidate_id, 'CALL:100')
        self.assertEqual(report.metrics['FUTURE:25']['tail_mean_overrun_cny'], 80)
        self.assertEqual(report.metrics['FUTURE:25']['probability_budget_overrun'], .5)
        self.assertEqual(report.metrics['FUTURE:25']['p95_peak_liquidity_cny'], 210)
        self.assertEqual(report.metrics['CALL:100']['tail_mean_overrun_cny'], 35)
        reversed_evaluation = replace(self.evaluation, candidates=dict(reversed(self.evaluation.candidates.items())))
        self.assertEqual(compare_pilot_selection(reversed_evaluation, protocol=self.protocol), report)

    def test_protocol_rejects_missing_scenario_and_altered_quote(self):
        wrong_quote = {**self.terms, 'CALL:100': dict(self.terms['CALL:100'], premium_quote_id='OTHER')}
        for protocol in (replace(self.protocol, candidate_terms=wrong_quote),
                         replace(self.protocol, candidate_terms={'FUTURE:25': self.terms['FUTURE:25']}),
                         replace(self.protocol, scenario_set_hash='different'),
                         replace(self.protocol, model_scenario_ids=('STRESS', 'M1', 'M2'))):
            with self.subTest(protocol=protocol), self.assertRaises(ValueError):
                compare_pilot_selection(self.evaluation, protocol=protocol)
        fewer_rows = {**self.evaluation.candidates, 'CALL:100': {
            **self.evaluation.candidates['CALL:100'], 'scenarios': {}}}
        with self.assertRaises(ValueError):
            compare_pilot_selection(replace(self.evaluation, candidates=fewer_rows), protocol=self.protocol)

    def test_nonfinite_modeled_cashflow_cannot_look_like_zero_overrun(self):
        unreliable = replace(self.evaluation, baseline={**self.evaluation.baseline, 'M1': math.nan})
        with self.assertRaises(ValueError):
            compare_pilot_selection(unreliable, protocol=self.protocol)

    def test_existing_batch_selection_survives_market_path_failure(self):
        result = run_batch_agent(ScriptedPort(), *inputs(), market_risk_inputs={})
        self.assertEqual(result['status'], 'EXAMPLE_COMPLETE')
        self.assertEqual(result['selection']['candidate_id'], 'AMERICAN_CALL')
        self.assertEqual(result['market_risk_pilot']['status'], 'SUSPENDED')
        self.assertTrue(result['market_risk_pilot']['issue'])

    def test_opt_in_batch_uses_one_frozen_table_and_real_valuation(self):
        source = json.loads((DATA / 'lithium_carbonate_market_risk_pilot_v1.json').read_text(encoding='utf-8'))
        base, spec = inputs()
        result = run_batch_agent(ScriptedPort(), base, spec, market_risk_inputs=dict(source, path_count=20))
        self.assertEqual(result['status'], 'EXAMPLE_COMPLETE')
        pilot = result['market_risk_pilot']
        self.assertEqual(pilot['status'], 'COMPLETE', pilot.get('issue'))
        self.assertEqual(pilot['classification'], 'SYNTHETIC_TEST_ONLY')
        quantities = {}
        for key, terms in pilot['candidate_terms'].items():
            quantities.setdefault(terms['product'], []).append(terms['quantity_tonnes'])
            self.assertTrue(pilot['metrics'][key]['eligible'], pilot['metrics'][key]['issues'])
            self.assertEqual(set(pilot['metrics'][key]['model_cashflows']),
                             set(pilot['protocol']['model_scenario_ids']))
        self.assertEqual({product: sorted(sizes) for product, sizes in quantities.items()}, {
            'FUTURE': [12, 25], 'AMERICAN_CALL': [50, 100], 'OTC_COLLAR': [29, 58],
            'OTC_ASIAN_CALL': [50, 50, 100, 100], 'OTC_ASIAN_PUT': [50, 50, 100, 100],
            'OTC_BARRIER_CALL': [50, 100], 'OTC_BARRIER_PUT': [50, 100],
        })
        self.assertEqual(set(pilot['metrics']), {'BASELINE', *pilot['candidate_terms']})
        self.assertEqual(len(pilot['model_paths']), 20)
        self.assertTrue(any(path['enterprise_path_cny_per_tonne'] != path['future_path_cny_per_tonne']
                            for path in pilot['model_paths']))
        self.assertIn(pilot['control_candidate_id'], pilot['metrics'])
        self.assertIn(pilot['model_candidate_id'], pilot['metrics'])
        self.assertEqual(len(pilot['metrics']['BASELINE']['model_cashflows']), 20)
        self.assertEqual(pilot['scenario_set_hash'], pilot['protocol']['scenario_set_hash'])
        self.assertEqual(pilot['price_basis']['fixed_stress'], result['batch']['pricing_basis'])
        self.assertEqual(pilot['price_basis']['model_enterprise'], source['enterprise_price_basis'])
        self.assertEqual(pilot['price_basis']['model_futures'], result['batch']['underlying_quote_id'])

        dates = pilot['dates']
        for key, terms in pilot['candidate_terms'].items():
            product = terms['product']
            metrics = pilot['metrics'][key]
            self.assertEqual(set(metrics['fixed_cashflows']), set(pilot['protocol']['hard_scenario_ids']))
            for group in ('fixed_cashflows', 'model_cashflows'):
                unhedged = pilot['metrics']['BASELINE'][group]
                for sid, flow in metrics[group].items():
                    expected = (unhedged[sid]['enterprise_cashflow_cny'] + flow['incremental_derivative_pnl_cny']
                                - flow['fee_cny'] - flow['funding_cost_cny'])
                    self.assertAlmostEqual(flow['enterprise_cashflow_cny'], expected)
            if not product.startswith('OTC'):
                continue
            flows = metrics['model_cashflows']
            for scenario in pilot['model_paths']:
                flow = flows[scenario['scenario_id']]
                futures = dict(zip(dates, scenario['future_path_cny_per_tonne'], strict=True))
                if product.startswith('OTC_ASIAN'):
                    path = [futures[day] for day in terms['observation_dates']]
                    average = sum(path) / len(path)
                    self.assertAlmostEqual(flow['path_state']['observed_average_cny_per_tonne'], average)
                    self.assertAlmostEqual(flow['path_state']['average_minus_procurement_fixing_cny_per_tonne'],
                                           average - scenario['enterprise_fixing_cny_per_tonne'])
                elif product.startswith('OTC_BARRIER'):
                    path = [futures[day] for day in terms['observation_dates']]
                    barrier = terms['barrier_cny_per_tonne']
                    hit = max(path) >= barrier if terms['barrier_type'] == 'UP_IN' else min(path) <= barrier
                    self.assertEqual(flow['path_state']['barrier_hit'], hit)
                else:
                    quantity = terms['quantity_tonnes']
                    put_intrinsic = quantity * max(terms['put_strike_cny_per_tonne'] - min(futures.values()), 0)
                    initial = quantity * spec['collar_quote_set']['collateral_rule']['initial_cny_per_tonne']
                    self.assertAlmostEqual(flow['margin_collateral_cny'], max(initial, put_intrinsic))
                    self.assertAlmostEqual(flow['peak_liquidity_cny'], flow['margin_collateral_cny']
                                           + flow['premium_paid_cny'] + flow['fee_cny'] + flow['funding_cost_cny'])

    def test_first_trading_observation_includes_a_return_from_as_of(self):
        _, market, batch = prepare_batch_example(*inputs())
        source = json.loads((DATA / 'lithium_carbonate_market_risk_pilot_v1.json').read_text(encoding='utf-8'))
        dates, paths = prepare_pilot_paths(batch, market, dict(source, path_count=1))
        baseline = next(row for row in batch['scenario_inputs'] if row['scenario_id'] == 'BASE')
        observed_days = [row['date'] for row in baseline['exercise_price_path']]
        self.assertEqual(dates, ['2030-01-01', *observed_days])
        prices = paths[0]['future_path_cny_per_tonne']
        self.assertEqual(prices[0], 100000)
        self.assertNotEqual(prices[1], prices[0])
