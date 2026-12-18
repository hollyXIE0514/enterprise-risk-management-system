import unittest
import json
from pathlib import Path
from backend.tests.test_derivative_simulation_candidates import CandidateTests, CALL
from backend.app.derivative.simulation_candidates import check_candidate_terms
from backend.app.derivative.simulation_american_call import value_american_call


class AmericanCallTests(unittest.TestCase):
    def setUp(self):
        f = CandidateTests()
        f.setUp()
        self.frozen, self.market = f.frozen, f.market
        self.decision = check_candidate_terms(CALL, self.frozen, self.market)
        self.scenarios = [{'scenario_id': 'UP', 'future_cny_per_tonne': 120000},
                          {'scenario_id': 'DOWN', 'future_cny_per_tonne': 80000}]

    def test_nonzero_vol_independent_fd_and_cashflow(self):
        v = value_american_call(self.decision, self.market, self.scenarios)
        self.assertEqual(v.status, 'TEST_CHECKED')
        oracle = json.loads((Path(__file__).resolve().parents[2] / '仿真数据' / '共享预期答案' /
                             '美式期货看涨非零波动率_v1.json').read_text(encoding='utf-8'))
        self.assertAlmostEqual(v.model_price_per_tonne,
                               oracle['expected_model_value_cny_per_tonne'],
                               delta=oracle['tree_comparison_tolerance_cny_per_tonne'])
        self.assertLess(abs(v.model_price_per_tonne - v.independent_fd_price_per_tonne), 80)
        self.assertEqual(v.scenario_cashflows['UP']['exercise_future_pnl_cny'], 400000)
        self.assertEqual(v.scenario_cashflows['DOWN']['exercise_future_pnl_cny'], 0)
        self.assertEqual(v.scenario_cashflows['UP']['net_derivative_pnl_cny'], 400000 - 120000)

    def test_wrong_exercise_style_suspends(self):
        bad = check_candidate_terms(dict(CALL, exercise_style='EUROPEAN'), self.frozen, self.market)
        self.assertEqual(value_american_call(bad, self.market, self.scenarios).status, 'SUSPENDED')

    def test_market_mutation_after_candidate_check_suspends(self):
        import copy
        altered = copy.deepcopy(self.market)
        altered['input_bundle']['market_snapshots'][0]['quotes'][1]['fields']['price_or_volatility']['value'] = .5
        self.assertEqual(value_american_call(self.decision, altered, self.scenarios).status, 'SUSPENDED')

    def test_zero_volatility_and_expiry_boundaries(self):
        from backend.app.derivative.pricing_tree import price_binomial_option
        self.assertEqual(price_binomial_option(120000, 100000, .04, 0, 0, 0,
                                               'CALL', 'AMERICAN', steps=10), 20000)
        self.assertEqual(price_binomial_option(80000, 100000, .04, 0, 0, .5,
                                               'CALL', 'AMERICAN', steps=10), 0)
