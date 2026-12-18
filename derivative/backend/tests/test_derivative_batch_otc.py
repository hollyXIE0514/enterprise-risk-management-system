import unittest

from backend.app.derivative.simulation_batch_agent import run_batch_agent
from backend.app.derivative.simulation_batch_example import render_example_contract
from backend.tests.test_derivative_batch_agent import ScriptedPort, inputs


PATH_PRODUCTS = {'OTC_ASIAN_CALL', 'OTC_ASIAN_PUT', 'OTC_BARRIER_CALL', 'OTC_BARRIER_PUT'}
ALL_PRODUCTS = PATH_PRODUCTS | {'OTC_COLLAR', 'AMERICAN_CALL', 'FUTURE'}


class BatchOtcTests(unittest.TestCase):
    def test_each_otc_variant_can_reach_review_and_produce_all_deliverables(self):
        for pick in sorted(PATH_PRODUCTS | {'OTC_COLLAR'}):
            with self.subTest(pick=pick):
                port = ScriptedPort(selected=pick, route='AMERICAN_LOGNORMAL_TREE')
                result = run_batch_agent(port, *inputs())
                self.assertEqual(result['status'], 'EXAMPLE_COMPLETE')
                self.assertEqual(set(result['available_products']), ALL_PRODUCTS)
                self.assertEqual(set(port.calls[1][1]['eligible']), ALL_PRODUCTS | {'BASELINE'})
                self.assertEqual(result['contract']['product'], pick)
                self.assertEqual(result['contract']['venue'], 'OTC')
                self.assertEqual(result['replay']['status'], 'COMPLETE')
                self.assertTrue(result['greeks']['metrics'])
                md = render_example_contract(result)
                self.assertIn(result['contract']['product_name'], md)
                if pick in PATH_PRODUCTS:
                    self.assertEqual(result['contract']['right'], pick.split('_')[-1])
                    self.assertEqual(len(result['contract']['observation_dates']), 3)
                    self.assertIn('抽样标准误', md)
                    cash = result['valuation']['scenario_cashflows']
                    self.assertIn('path_state', cash['UP'])
                    if pick == 'OTC_ASIAN_PUT':
                        self.assertGreater(cash['DOWN']['gross_payoff_cny'], 0)
                        self.assertLess(result['greeks']['metrics']['delta']['position'], 0)

    def test_unusable_observation_dates_exclude_one_candidate_only(self):
        base, spec = inputs()
        for bad in (q for q in spec['path_option_quote_set']['quotes'] if q['product'] == 'OTC_ASIAN_PUT'):
            bad['observation_dates'][0] = '2030-06-01'
        result = run_batch_agent(ScriptedPort(selected='OTC_COLLAR'), base, spec)
        self.assertEqual(result['status'], 'EXAMPLE_COMPLETE')
        self.assertEqual(set(result['available_products']), ALL_PRODUCTS - {'OTC_ASIAN_PUT'})
        self.assertIn('观察日', result['excluded_products']['OTC_ASIAN_PUT'])

    def test_asian_put_can_choose_a_different_quoted_strike(self):
        picked = 'OTC_ASIAN_PUT'
        port = ScriptedPort(selected=picked, offer_product=picked, offer_index=1)
        result = run_batch_agent(port, *inputs())
        self.assertEqual(result['contract']['strike_cny_per_tonne'], 95000)
        self.assertEqual(result['contract']['premium_paid_cny'], 322000)
        self.assertEqual(result['replay']['status'], 'COMPLETE')

    def test_barrier_cashflow_depends_on_observations_at_identical_fixing_price(self):
        from backend.app.derivative.simulation_path_options import path_option_state

        terms = {'product': 'OTC_BARRIER_CALL', 'right': 'CALL', 'strike_cny_per_tonne': 100,
                 'barrier_type': 'UP_IN', 'barrier_cny_per_tonne': 115, 'touch_rule': 'AT_OR_BEYOND',
                 'observation_dates': ['2030-06-03', '2030-06-05', '2030-06-07']}
        hit = dict(zip(terms['observation_dates'], (105, 115, 110)))
        no_hit = dict(zip(terms['observation_dates'], (105, 114, 110)))
        self.assertEqual(path_option_state(terms, hit)['payoff_cny_per_tonne'], 10)
        self.assertEqual(path_option_state(terms, no_hit)['payoff_cny_per_tonne'], 0)

    def test_default_review_preserves_paired_stress_outcomes(self):
        port = ScriptedPort(selected='OTC_BARRIER_CALL')
        result = run_batch_agent(port, *inputs())
        review_payload = port.calls[1][1]
        self.assertEqual(review_payload['fixing_prices_cny_per_tonne']['UP_NO_TOUCH'],
                         review_payload['fixing_prices_cny_per_tonne']['UP_TOUCH_RETRACE'])
        barrier = review_payload['eligible']['OTC_BARRIER_CALL']
        self.assertFalse(barrier['scenario_path_outcomes']['UP_NO_TOUCH']['barrier_hit'])
        self.assertTrue(barrier['scenario_path_outcomes']['UP_TOUCH_RETRACE']['barrier_hit'])
        self.assertLess(barrier['scenario_cashflow_improvement_cny']['UP_NO_TOUCH'], 0)
        self.assertGreater(barrier['scenario_cashflow_improvement_cny']['UP_TOUCH_RETRACE'], 0)
        self.assertEqual(result['replay']['status'], 'COMPLETE')
        self.assertFalse(result['replay']['scenarios']['UP_NO_TOUCH']['days'][-1]['path_state']['barrier_hit'])
