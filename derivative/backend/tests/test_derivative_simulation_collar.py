"""The OTC collar is a synthetic test candidate, not a production route."""

import copy
import json
import unittest
from dataclasses import replace
from pathlib import Path

from backend.app.derivative.simulation_assumptions import freeze_assumptions
from backend.app.derivative.simulation_candidates import check_candidate_terms, collar_max_quantity
from backend.app.derivative.simulation_collar import value_collar
from backend.app.derivative.simulation_evaluation import evaluate_candidates
from backend.app.derivative.simulation_runner import run_simulation
from backend.app.derivative.simulation_output import build_test_output
from backend.app.derivative.simulation_console import render_summary
from backend.tests.test_derivative_simulation_assumptions import FIXTURE, RAW
from backend.tests.test_derivative_simulation_candidates import FUTURE, CALL


ROOT = Path(__file__).resolve().parents[2]
COLLAR = {
    'candidate_id': 'O1', 'product': 'OTC_COLLAR', 'contract_month': '2030-07',
    'direction': 'LONG', 'quantity_tonnes': 10, 'quote_id': 'SYN_FUTURE_PRICE',
    'call_quote_id': 'SIM_OTC_COLLAR_CALL_ASK_203007_105000',
    'put_quote_id': 'SIM_OTC_COLLAR_PUT_BID_203007_95000',
    'call_strike_cny_per_tonne': 105000, 'put_strike_cny_per_tonne': 95000,
    'exercise_style': 'EUROPEAN',
}


def collar_fixture():
    fixture = copy.deepcopy(FIXTURE)
    path = ROOT / '仿真数据' / '共享补充数据' / '场外领口测试报价_v1.json'
    fixture['simulation_collar_quotes'] = json.loads(path.read_text(encoding='utf-8'))
    return fixture


class CollarCandidateTests(unittest.TestCase):
    def setUp(self):
        self.fixture = collar_fixture()
        self.frozen = freeze_assumptions(RAW, self.fixture,
                                         prompt_version='collar-test-v1', response_id='scripted')

    def test_valid_two_leg_collar_and_mismatched_legs(self):
        accepted = check_candidate_terms(COLLAR, self.frozen, self.fixture)
        self.assertTrue(accepted.accepted, accepted.issues)
        for changed in (
            dict(COLLAR, put_quote_id='MISSING'),
            dict(COLLAR, put_strike_cny_per_tonne=96000),
            dict(COLLAR, call_strike_cny_per_tonne=94000),
            dict(COLLAR, exercise_style='AMERICAN'),
            dict(COLLAR, quantity_tonnes=41),
        ):
            with self.subTest(changed=changed):
                self.assertFalse(check_candidate_terms(changed, self.frozen, self.fixture).accepted)

    def test_quote_permission_and_generation_are_required(self):
        changes = (
            ('source_and_permission', 'external_model_transfer', False),
            ('source_and_permission', 'internal_calculation', False),
            ('source_and_permission', 'display', False),
            ('source_and_permission', 'source_class', 'UNKNOWN'),
            (None, 'as_of', '2029-12-31T09:00:00+08:00'),
            (None, 'expiry', '2031-07-01'),
        )
        for group, key, value in changes:
            with self.subTest(key=key, value=value):
                fixture = collar_fixture()
                target = fixture['simulation_collar_quotes']
                (target[group] if group else target)[key] = value
                frozen = freeze_assumptions(RAW, fixture,
                                            prompt_version='collar-test-v1', response_id='scripted')
                self.assertFalse(check_candidate_terms(COLLAR, frozen, fixture).accepted)

    def test_pricing_and_frozen_cashflow_are_independently_checked(self):
        decision = check_candidate_terms(COLLAR, self.frozen, self.fixture)
        scenarios = self.fixture['scenario_set']['scenarios']
        value = value_collar(decision, self.fixture, scenarios)
        self.assertEqual(value.status, 'TEST_CHECKED')
        self.assertAlmostEqual(value.model_price_per_tonne,
                               value.independent_quadrature_price_per_tonne, delta=25)
        self.assertEqual(value.premium_paid_cny, 5000)
        self.assertEqual(value.scenario_cashflows['BASE']['net_derivative_pnl_cny'], -5000)
        self.assertEqual(value.scenario_cashflows['UP']['net_derivative_pnl_cny'], 145000)
        self.assertEqual(value.scenario_cashflows['DOWN']['net_derivative_pnl_cny'], -155000)

    def test_short_put_stress_uses_liquidity_budget(self):
        scenarios = self.fixture['scenario_set']['scenarios']
        small = check_candidate_terms(COLLAR, self.frozen, self.fixture)
        small_value = value_collar(small, self.fixture, scenarios)
        small_row = evaluate_candidates(self.frozen, [small], [small_value], scenarios).candidates['O1']
        self.assertTrue(small_row['eligible'])
        self.assertEqual(small_row['scenarios']['DOWN']['margin_collateral_cny'], 150000)
        self.assertLess(small_row['scenarios']['DOWN']['peak_liquidity_cny'], 200000)

        constrained = freeze_assumptions(dict(RAW, liquidity_budget_cny=200000), self.fixture,
                                         prompt_version='collar-test-v1', response_id='scripted')
        self.assertEqual(collar_max_quantity(constrained, self.fixture), 12)
        large = check_candidate_terms(dict(COLLAR, quantity_tonnes=20), constrained, self.fixture)
        self.assertFalse(large.accepted)
        self.assertIn('liquidity_budget_exceeded', large.issues)
        # The evaluator checks funds independently of the proposal gate.
        forced = replace(large, accepted=True, issues=())
        large_value = value_collar(forced, self.fixture, scenarios)
        large_row = evaluate_candidates(constrained, [forced], [large_value], scenarios).candidates['O1']
        self.assertFalse(large_row['eligible'])
        self.assertEqual(large_row['issues'], ['liquidity_budget_exceeded'])


class CollarRouteTests(unittest.TestCase):
    def test_invalid_source_is_rejected_before_quote_is_sent_to_model(self):
        fixture = collar_fixture()
        fixture['simulation_collar_quotes']['source_and_permission']['source_class'] = 'UNKNOWN'

        class Recorder:
            def __init__(self):
                self.calls = []

            def complete_json(self, stage, payload):
                self.calls.append(stage)
                return {'assumptions': RAW}

        port = Recorder()
        with self.assertRaises(ValueError):
            run_simulation(port, fixture)
        self.assertEqual(port.calls, ['ASSUMPTIONS'])

    def test_llm_can_compare_and_select_collar_with_two_leg_draft(self):
        class ScriptedPort:
            def __init__(self):
                self.calls = []

            def complete_json(self, stage, payload):
                self.calls.append((stage, payload))
                if stage == 'ASSUMPTIONS':
                    return {'assumptions': RAW}
                if stage == 'CANDIDATES':
                    return {'candidates': [FUTURE, CALL, COLLAR]}
                rows = payload['evaluations']['candidates']
                metric = 'UP.enterprise_cashflow_cny'
                return {'candidate_id': 'O1', 'input_hash': payload['input_hash'],
                        'scenario_set_hash': payload['scenario_set_hash'],
                        'cited_metrics': {
                            'O1': {metric: rows['O1']['metrics'][metric]},
                            'C1': {metric: rows['C1']['metrics'][metric]}},
                        'tradeoff': 'The collar has a smaller net premium but downside short-put exposure.'}

        port = ScriptedPort()
        run = run_simulation(port, collar_fixture())
        self.assertEqual(run.status, 'TEST_COMPLETE')
        self.assertTrue(run.evaluations.candidates['O1']['eligible'])
        self.assertEqual(run.selection.candidate_id, 'O1')
        self.assertIn('OTC_COLLAR', port.calls[1][1]['allowed_products'])
        self.assertEqual(port.calls[1][1]['collar_max_quantity_tonnes'], 40)
        self.assertNotIn('scenario_set', str(port.calls[1][1]))
        output = build_test_output(run)
        draft = output['test_contract_draft']
        self.assertEqual(draft['status'], 'TEST_DRAFT_ONLY')
        self.assertEqual([(leg['position_side'], leg['option_type']) for leg in draft['legs']],
                         [('LONG', 'CALL'), ('SHORT', 'PUT')])
        self.assertEqual(output['candidate_contract_drafts'][0]['candidate_id'], 'O1')
        self.assertTrue(output['candidate_contract_drafts'][0]['eligible'])
        self.assertEqual(output['formal_bundle']['status'], 'SUSPENDED')
        comparison = dict(output)
        comparison['selection'] = {**output['selection'], 'candidate_id': 'C1'}
        summary = render_summary(comparison, 'synthetic-result.json')
        self.assertIn('已比较候选 O1', summary)
        self.assertIn('场外领口期权', summary)
        self.assertIn('理论净价', summary)
        self.assertIn('领口候选草案：已生成', summary)

    def test_collar_enabled_run_cannot_report_complete_without_checked_collar(self):
        class NoCollarPort:
            def complete_json(self, stage, payload):
                if stage == 'ASSUMPTIONS':
                    return {'assumptions': RAW}
                if stage == 'CANDIDATES':
                    return {'candidates': [FUTURE, CALL]}
                rows = payload['evaluations']['candidates']
                metric = 'UP.enterprise_cashflow_cny'
                return {'candidate_id': 'C1', 'input_hash': payload['input_hash'],
                        'scenario_set_hash': payload['scenario_set_hash'],
                        'cited_metrics': {'C1': {metric: rows['C1']['metrics'][metric]},
                                          'F1': {metric: rows['F1']['metrics'][metric]}},
                        'tradeoff': 'The American call protects against a price rise.'}

        run = run_simulation(NoCollarPort(), collar_fixture())
        self.assertEqual(run.status, 'SUSPENDED')
        self.assertIn('checked_collar_required', run.issues)
