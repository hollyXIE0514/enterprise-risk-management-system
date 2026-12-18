import unittest
from backend.tests.test_derivative_simulation_assumptions import AssumptionTests, RAW
from backend.app.derivative.simulation_candidates import check_candidate_terms


FUTURE = {'candidate_id': 'F1', 'product': 'FUTURE', 'contract_month': '2030-07',
          'direction': 'LONG', 'quantity_tonnes': 20, 'quote_id': 'SYN_FUTURE_PRICE'}
CALL = {'candidate_id': 'C1', 'product': 'AMERICAN_CALL', 'contract_month': '2030-07',
        'direction': 'LONG', 'quantity_tonnes': 20, 'quote_id': 'SYN_FUTURE_PRICE',
        'premium_quote_id': 'SIM_AMERICAN_CALL_ASK_203007_100000', 'strike_cny_per_tonne': 100000,
        'exercise_style': 'AMERICAN'}


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.frozen = AssumptionTests().freeze()
        self.market = self.frozen.fixture

    def test_accept_future_and_american_call(self):
        for item in (FUTURE, CALL):
            with self.subTest(item=item['product']):
                d = check_candidate_terms(item, self.frozen, self.market)
                self.assertTrue(d.accepted, d.issues)
                self.assertEqual(d.input_hash, self.frozen.input_hash)
                with self.assertRaises(TypeError):
                    d.terms['quantity_tonnes'] = 999

    def test_reject_unsupported_quote_style_and_quantity(self):
        cases = [dict(CALL, product='COLLAR'), dict(CALL, premium_quote_id='FAKE'),
                 dict(CALL, premium_quote_id='SYN_OPTION_ASK'),
                 dict(CALL, strike_cny_per_tonne=110000),
                 dict(CALL, exercise_style='EUROPEAN'), dict(CALL, quantity_tonnes=50),
                 dict(CALL, strike_cny_per_tonne='100000 CNY'), dict(CALL, option_price=5)]
        cases.append(dict(FUTURE, premium_quote_id='SIM_AMERICAN_CALL_ASK_203007_100000', exercise_style='AMERICAN'))
        for item in cases:
            with self.subTest(item=item):
                self.assertFalse(check_candidate_terms(item, self.frozen, self.market).accepted)

    def test_budget_and_month_rejection(self):
        tiny = AssumptionTests().freeze(dict(RAW, premium_budget_cny=1000))
        self.assertFalse(check_candidate_terms(CALL, tiny, tiny.fixture).accepted)
        self.assertFalse(check_candidate_terms(dict(CALL, contract_month='2030-08'), self.frozen, self.market).accepted)
