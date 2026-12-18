import unittest
from backend.tests.test_derivative_simulation_american_call import AmericanCallTests
from backend.tests.test_derivative_simulation_candidates import FUTURE
from backend.app.derivative.simulation_candidates import check_candidate_terms
from backend.app.derivative.simulation_american_call import value_american_call
from backend.app.derivative.simulation_evaluation import evaluate_candidates, check_llm_selection
from backend.app.derivative.simulation_batch_example import prepare_batch_example
from backend.tests.test_derivative_batch_example import inputs


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        case = AmericanCallTests()
        case.setUp()
        self.frozen, self.market, self.scenarios = case.frozen, case.market, case.scenarios
        self.future = check_candidate_terms(FUTURE, self.frozen, self.market)
        self.call = case.decision
        self.value = value_american_call(self.call, self.market, self.scenarios)
        self.e = evaluate_candidates(self.frozen, [self.future, self.call], [self.value], self.scenarios)

    def test_same_scenarios_and_cashflow_accounting(self):
        self.assertEqual(set(self.e.baseline), {'UP', 'DOWN'})
        self.assertEqual(self.e.baseline['UP'], -4800000)
        up = self.e.candidates['C1']['scenarios']['UP']
        self.assertEqual(up['incremental_derivative_pnl_cny'], 280000)
        self.assertEqual(up['premium_paid_cny'], 120000)
        self.assertEqual(up['fee_cny'], 160)
        self.assertEqual(up['margin_collateral_cny'], 0)
        self.assertEqual(self.e.candidates['F1']['scenarios']['UP']['margin_collateral_cny'], 240000)
        self.assertAlmostEqual(up['enterprise_cashflow_cny'] - self.e.baseline['UP'],
                               280000 - 160 - 120000 * (-__import__('math').log(.98)))

    def test_selection_checks_hash_metrics_and_tradeoff(self):
        metric = self.e.candidates['C1']['metrics']['DOWN.enterprise_cashflow_cny']
        peer = self.e.candidates['F1']['metrics']['DOWN.enterprise_cashflow_cny']
        raw = {'candidate_id': 'C1', 'input_hash': self.frozen.input_hash,
               'scenario_set_hash': self.e.scenario_set_hash,
               'cited_metrics': {'C1': {'DOWN.enterprise_cashflow_cny': metric},
                                 'F1': {'DOWN.enterprise_cashflow_cny': peer}},
               'tradeoff': 'premium for upside protection'}
        self.assertTrue(check_llm_selection(raw, self.e).accepted)
        self.assertEqual(check_llm_selection(raw, self.e).cited_metrics, raw['cited_metrics'])
        for bad in (dict(raw, candidate_id='BAD'), dict(raw, input_hash='stale'),
                    dict(raw, scenario_set_hash='stale'),
                    dict(raw, cited_metrics={'C1': {'DOWN.enterprise_cashflow_cny': 1}}),
                    dict(raw, cited_metrics={'C1': {'DOWN.enterprise_cashflow_cny': metric}}),
                    dict(raw, tradeoff='')):
            self.assertFalse(check_llm_selection(bad, self.e).accepted)

    def test_interim_futures_crash_counts_for_liquidity(self):
        scenarios = [{'scenario_id': 'FLAT_STRESS', 'future_cny_per_tonne': 100000,
                      'future_path_cny_per_tonne': [100000, 60000, 100000]}]
        result = evaluate_candidates(self.frozen, [self.future], [], scenarios)
        self.assertFalse(result.candidates['F1']['eligible'])

    def test_zero_basis_reproduces_current_cashflows(self):
        same_price = [dict(s, enterprise_fixing_cny_per_tonne=s['future_cny_per_tonne'])
                      for s in self.scenarios]
        actual = evaluate_candidates(self.frozen, [self.future, self.call], [self.value], same_price)
        self.assertEqual(actual.baseline, self.e.baseline)
        self.assertEqual(actual.candidates, self.e.candidates)

    def test_purchase_and_existing_hedge_follow_respective_benchmarks(self):
        frozen, market, _ = prepare_batch_example(*inputs())
        future = check_candidate_terms(dict(FUTURE, quote_id='SYN_FUTURE_PRICE',
                                            contract_month='2030-07'), frozen, market)
        base = {'scenario_id': 'SAME', 'future_cny_per_tonne': 100000}
        scenarios = [base, dict(base, scenario_id='BASIS', enterprise_fixing_cny_per_tonne=101000)]
        result = evaluate_candidates(frozen, [future], [], scenarios)
        flows = result.candidates['F1']['scenarios']
        self.assertEqual(result.baseline['BASIS'] - result.baseline['SAME'], -300000)
        self.assertEqual(flows['BASIS']['enterprise_cashflow_cny'] -
                         flows['SAME']['enterprise_cashflow_cny'], -300000)
        self.assertEqual(flows['BASIS']['incremental_derivative_pnl_cny'], 0)
        self.assertEqual(flows['BASIS']['peak_liquidity_cny'], flows['SAME']['peak_liquidity_cny'])

    def test_sampled_path_cannot_change_fixed_stress_eligibility(self):
        fixed = {'scenario_id': 'FLAT', 'future_cny_per_tonne': 100000}
        sampled = dict(fixed, scenario_id='MODEL_1', enterprise_fixing_cny_per_tonne=100000,
                       future_path_cny_per_tonne=[100000, 60000, 100000])
        result = evaluate_candidates(self.frozen, [self.future], [], [fixed, sampled],
                                     hard_scenario_ids=('FLAT',))
        candidate = result.candidates['F1']
        self.assertTrue(candidate['eligible'])
        self.assertGreater(candidate['scenarios']['MODEL_1']['peak_liquidity_cny'],
                           self.frozen.assumptions['liquidity_budget_cny'])

    def test_rejects_incomplete_joint_paths_and_invalid_hard_scenario_ids(self):
        fixed = {'scenario_id': 'FLAT', 'future_cny_per_tonne': 100000}
        missing = dict(fixed, scenario_id='MODEL_1')
        mismatch = dict(missing, enterprise_fixing_cny_per_tonne=100000,
                        future_path_cny_per_tonne=[100000, 101000])
        wrong_enterprise_fixing = dict(missing, enterprise_fixing_cny_per_tonne=100000,
                                       future_path_cny_per_tonne=[100000, 100000],
                                       enterprise_path_cny_per_tonne=[100000, 101000])
        wrong_enterprise_length = dict(wrong_enterprise_fixing, enterprise_path_cny_per_tonne=[100000])
        for scenarios, hard_ids in (([fixed], ['OTHER']), ([fixed], []),
                                    ([fixed, missing], ['FLAT']), ([fixed, mismatch], ['FLAT']),
                                    ([fixed, wrong_enterprise_fixing], ['FLAT']),
                                    ([fixed, wrong_enterprise_length], ['FLAT'])):
            with self.subTest(scenarios=scenarios, hard_ids=hard_ids), self.assertRaises(ValueError):
                evaluate_candidates(self.frozen, [self.future], [], scenarios, hard_scenario_ids=hard_ids)

    def test_one_eligible_call_can_be_chosen_against_baseline(self):
        oversized = check_candidate_terms(dict(FUTURE, quantity_tonnes=40), self.frozen, self.market)
        e = evaluate_candidates(self.frozen, [oversized, self.call], [self.value], self.scenarios)
        self.assertFalse(e.candidates['F1']['eligible'])
        key = 'UP.enterprise_cashflow_cny'
        choice = {'candidate_id': 'C1', 'input_hash': e.input_hash,
                  'scenario_set_hash': e.scenario_set_hash,
                  'cited_metrics': {'C1': {key: e.candidates['C1']['metrics'][key]},
                                    'BASELINE': {key: e.baseline['UP']}},
                  'tradeoff': 'Pay the premium to protect rising purchase costs.'}
        selected = check_llm_selection(choice, e)
        self.assertTrue(selected.accepted, selected.issues)
        self.assertEqual(selected.comparison_mode, 'BASELINE_COMPARISON')
        self.assertFalse(check_llm_selection(dict(choice, cited_metrics={'C1': choice['cited_metrics']['C1']}), e).accepted)
        self.assertFalse(check_llm_selection(dict(choice, cited_metrics={'C1': choice['cited_metrics']['C1'],
            'BASELINE': {key: 1}}), e).accepted)
        self.assertFalse(check_llm_selection(dict(choice, candidate_id='F1'), e).accepted)
        baseline_choice = dict(choice, candidate_id='BASELINE',
                               tradeoff='Avoid premium while accepting the rising-price exposure.')
        baseline_selected = check_llm_selection(baseline_choice, e)
        self.assertTrue(baseline_selected.accepted, baseline_selected.issues)
        self.assertEqual(baseline_selected.comparison_mode, 'BASELINE_SELECTED')
