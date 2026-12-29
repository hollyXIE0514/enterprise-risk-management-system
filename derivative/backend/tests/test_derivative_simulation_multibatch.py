import json
from pathlib import Path
import unittest

from backend.app.derivative import simulation_multibatch as simulation


DATA = Path(__file__).resolve().parents[2] / '仿真数据' / '湖南裕能业务原型_v2.json'


class MultibatchSimulationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = json.loads(DATA.read_text(encoding='utf-8'))
        cls.case['market']['path_count'] = 100
        cls.result = simulation.run_multibatch(cls.case)

    def test_pricing_routes_match_actual_methods_without_changing_offer_terms(self):
        routes = self.result['pricing_routes']
        self.assertEqual(routes['input_hash'], self.result['input_hash'])
        self.assertEqual(set(routes['by_quote']), set(self.result['quotes']))
        for profile in self.result['profiles'].values():
            for contract in profile['comparison_contracts'].values():
                for leg in contract['legs']:
                    self.assertEqual(routes['by_quote'][leg['offer_id']]['method_id'], leg['model'])

    def test_position_is_calculated_by_date_and_existing_hedge_once(self):
        self.assertEqual((self.result['dates'][0], self.result['dates'][-1]), ('2026-06-22', '2026-08-12'))
        self.assertEqual(self.result['market_model']['method'], 'GARCH_1_1_SYNTHETIC_SHOCK_RESAMPLING')
        self.assertEqual(self.result['profiles']['BASE']['residual_tonnes'],
                         {'2026-07-10': 45, '2026-08-12': -50})
        self.assertEqual(self.result['profiles']['ALIGNED']['residual_tonnes'],
                         {'2026-07-10': 10, '2026-08-12': -5})
        self.assertEqual(self.result['profiles']['LOW_PASS_THROUGH']['residual_tonnes'],
                         {'2026-07-10': 35, '2026-08-12': -60})

    def test_flat_and_basis_shock_use_the_dated_business_legs(self):
        base = self.result['profiles']['BASE']
        self.assertAlmostEqual(base['stress_baseline']['FLAT'], 1_000_000)
        # July 8 is step 12 of the first 14-step rise. Half of 15 linked tonnes fix then.
        self.assertAlmostEqual(base['stress_baseline']['SPOT_BASIS_UP'],
                               900_000 - 7.5 * 10_000 * (2 / 14))

    def test_exchange_and_otc_candidates_share_one_ranking(self):
        base = self.result['profiles']['BASE']
        families = {leg['product'] for row in base['candidates'].values() for leg in row['legs']}
        self.assertTrue({'FUTURE', 'AMERICAN_CALL', 'AMERICAN_PUT', 'LISTED_COLLAR', 'OTC_COLLAR',
                         'OTC_ASIAN_CALL', 'OTC_ASIAN_PUT', 'OTC_BARRIER_CALL', 'OTC_BARRIER_PUT'} <= families)
        self.assertTrue(any(len(row['legs']) == 2 for row in base['candidates'].values()))
        self.assertEqual(set(base['ranking']), {key for key, row in base['candidates'].items() if not row['issues']})
        eligible_otc = 0
        for key, row in base['candidates'].items():
            if any(leg['venue'] == 'OTC' for leg in row['legs']):
                self.assertNotIn('venue_not_permitted', row['issues'])
                self.assertIsNotNone(row['tail_shortfall_cny'])
                eligible_otc += key in base['ranking']
        self.assertGreater(eligible_otc, 0)
        chosen = base['ranking'][0]
        self.assertEqual(set(base['holdouts']), {'INDEPENDENT_WINDOWS', 'VOLATILE_WIDE_BASIS'})
        for comparison in base['holdouts'].values():
            self.assertIn(chosen, comparison)
            self.assertIn('BASELINE', comparison)

    def test_no_new_trade_remains_eligible_and_wins_if_spending_is_infeasible(self):
        case = json.loads(DATA.read_text(encoding='utf-8'))
        case['market']['path_count'] = 100
        case['policy']['premium_budget_cny'] = 0
        case['policy']['incremental_liquidity_budget_cny'] = 0
        result = simulation.run_multibatch(case)
        self.assertEqual(result['profiles']['BASE']['ranking'], ['BASELINE'])

    def test_changing_an_independent_window_cannot_change_the_frozen_ranking(self):
        case = json.loads(DATA.read_text(encoding='utf-8'))
        case['market']['path_count'] = 100
        case['market']['windows'][1]['path_seed'] += 15
        resampled = simulation.run_multibatch(case)
        self.assertNotEqual(resampled['path_hashes']['INDEPENDENT_WINDOWS'],
                            self.result['path_hashes']['INDEPENDENT_WINDOWS'])
        self.assertEqual(resampled['path_hashes']['DECISION'], self.result['path_hashes']['DECISION'])
        for profile, result in resampled['profiles'].items():
            self.assertEqual(result['ranking'], self.result['profiles'][profile]['ranking'])

    def test_futures_use_path_for_liquidity_and_terminal_price_for_pnl(self):
        params = {**self.case['quotes'], 'annual_funding_rate': 0, 'round_trip_fee_cny_per_tonne_per_leg': 0,
                  'margin_rate': 0.1}
        offer = {'product': 'FUTURE', 'option_fee_legs': 0, 'series': 'LC', 'expiry': 'end',
                 'entry_cny_per_tonne': 100, 'premium': 0, 'direction': 1}
        indices = {'start': 0, 'middle': 1, 'end': 2}
        dipped = simulation._unit_cash(offer, {'LC': [100, 80, 100]}, indices, [1 / 365] * 2, params)
        flat = simulation._unit_cash(offer, {'LC': [100, 100, 100]}, indices, [1 / 365] * 2, params)
        self.assertEqual(dipped.pnl, flat.pnl)
        self.assertEqual(max(dipped.liquidity), 28)
        self.assertEqual(max(flat.liquidity), 10)

    def test_unknown_profile_date_and_non_synthetic_input_fail_closed(self):
        case = json.loads(DATA.read_text(encoding='utf-8'))
        case['classification'] = 'VERIFIED'
        with self.assertRaisesRegex(ValueError, 'SYNTHETIC_TEST_ONLY'):
            simulation.run_multibatch(case)
        case['classification'] = 'SYNTHETIC_TEST_ONLY'
        case['business']['profiles'][0]['linked_sales'][0]['dates'] = ['2026-07-11']
        with self.assertRaisesRegex(ValueError, '日期'):
            simulation.run_multibatch(case)
