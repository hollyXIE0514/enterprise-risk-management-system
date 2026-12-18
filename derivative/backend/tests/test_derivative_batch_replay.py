import json
import unittest
from datetime import date
from unittest.mock import patch

from backend.app.derivative.simulation_american_call import price_american_futures_call
from backend.app.derivative.simulation_batch_agent import run_batch_agent
from backend.tests.test_derivative_batch_agent import ScriptedPort, inputs
from backend.tests.test_derivative_batch_example import DATA


class BatchReplayTests(unittest.TestCase):
    def test_call_replay_prices_each_day_and_reconciles_cash_at_fixing(self):
        result = run_batch_agent(ScriptedPort(route='AMERICAN_LOGNORMAL_TREE'), *inputs())
        replay = result['replay']
        self.assertEqual(replay['status'], 'COMPLETE')
        self.assertEqual(replay['classification'], 'SYNTHETIC_TEST_ONLY')
        self.assertEqual(replay['pricing_model_id'], result['contract']['pricing_model_id'])
        up = replay['scenarios']['UP']
        opening, first_mark, middle = up['days'][:3]
        fixing = up['days'][-1]
        self.assertEqual(opening['cashflow_with_new_cny'], -600800)
        self.assertEqual(middle['cashflow_with_new_cny'], 0)
        self.assertEqual(fixing['date'], result['batch']['pricing_date'])
        self.assertEqual(fixing['future_cny_per_tonne'], result['scenario_inputs'][1]['future_cny_per_tonne'])
        pricing = result['valuation']['diagnostics']['pricing_inputs']
        remaining = date.fromisoformat(fixing['date']) - date.fromisoformat(middle['date'])
        expected = price_american_futures_call(middle['future_cny_per_tonne'], 100000,
                    pricing['volatility'], remaining.days / 365, pricing['annual_rate'], method='TREE')
        self.assertAlmostEqual(middle['position_mark_before_settlement_cny'], expected * 100, places=2)
        self.assertNotEqual(first_mark['position_mark_before_settlement_cny'],
                            opening['position_mark_before_settlement_cny'])
        self.assertEqual([flow['category'] for flow in up['cashflows']].count('PREMIUM'), 1)
        for sid, path in replay['scenarios'].items():
            self.assertEqual(path['status'], 'COMPLETE')
            terminal = path['days'][-1]
            scenario = result['scenarios'][sid]
            self.assertAlmostEqual(terminal['cumulative_without_new_cny'], scenario['baseline_cashflow_cny'])
            self.assertAlmostEqual(terminal['cumulative_with_new_cny'], scenario['enterprise_cashflow_cny'])
            self.assertAlmostEqual(path['net_improvement_cny'], scenario['cashflow_improvement_cny'])
            self.assertAlmostEqual(path['peak_liquidity_cny'], scenario['peak_liquidity_cny'])
        down = replay['scenarios']['DOWN']
        self.assertEqual(down['gross_derivative_settlement_cny'], 0)
        self.assertAlmostEqual(down['net_improvement_cny'], -612921.62, places=2)

    def test_marks_before_fixing_do_not_read_a_later_price(self):
        port = ScriptedPort(route='AMERICAN_LOGNORMAL_TREE')
        old = run_batch_agent(port, *inputs())
        base, spec = inputs()
        path = next(row['exercise_price_path'] for row in base['scenario_set']['scenarios'] if row['scenario_id'] == 'UP')
        next(row for row in path if row['date'] == spec['batch']['pricing_date'])['future_cny_per_tonne'] += 2500
        new = run_batch_agent(ScriptedPort(route='AMERICAN_LOGNORMAL_TREE'), base, spec)
        before, after = [r['replay']['scenarios']['UP'] for r in (old, new)]
        self.assertEqual(before['days'][:-1], after['days'][:-1])
        self.assertAlmostEqual(after['net_improvement_cny'] - before['net_improvement_cny'], 2500 * 100)

    def test_futures_realizes_daily_variation_and_tracks_margin_separately(self):
        r = run_batch_agent(ScriptedPort(selected='FUTURE'), *inputs())
        down = r['replay']['scenarios']['DOWN']
        opening, _, middle = down['days'][:3]
        terminal = down['days'][-1]
        quantity = r['contract']['quantity_tonnes']
        self.assertGreater(opening['collateral_before_close_cny'], 0)
        self.assertEqual(middle['cashflow_without_new_cny'], 0)
        self.assertAlmostEqual(middle['cashflow_with_new_cny'], (90000 - 100000) * quantity)
        self.assertEqual(terminal['collateral_after_close_cny'], 0)
        self.assertAlmostEqual(down['gross_derivative_settlement_cny'],
                               quantity * (terminal['future_cny_per_tonne'] - 100000))
        self.assertAlmostEqual(down['peak_liquidity_cny'], r['scenarios']['DOWN']['peak_liquidity_cny'])

    def test_collar_replays_signed_net_mark_and_settlement(self):
        base, spec = inputs()
        spec['collar_quote_set'] = json.loads((DATA / '共享补充数据' / '场外领口测试报价_v1.json')
                                              .read_text(encoding='utf-8'))
        spec['batch'].update(pricing_date='2030-07-01', pricing_window_end='2030-07-01')
        spec['option_quote_set']['quotes'][0]['expiry'] = '2030-07-01'
        r = run_batch_agent(ScriptedPort(selected='OTC_COLLAR'), base, spec)
        self.assertEqual(r['replay']['status'], 'COMPLETE')
        self.assertLess(r['replay']['scenarios']['DOWN']['gross_derivative_settlement_cny'], 0)
        self.assertAlmostEqual(r['replay']['scenarios']['DOWN']['net_improvement_cny'],
                               r['scenarios']['DOWN']['cashflow_improvement_cny'])

    def test_mismatched_replay_does_not_publish_unreconciled_path(self):
        from backend.app.derivative import simulation_batch_replay as replay_module
        price = replay_module.price_american_futures_call

        def wrong_terminal(forward, strike, volatility, expiry_years, annual_rate, *, method):
            value = price(forward, strike, volatility, expiry_years, annual_rate, method=method)
            return value + 10 if expiry_years == 0 and forward > 115000 else value

        with patch.object(replay_module, 'price_american_futures_call', side_effect=wrong_terminal):
            r = run_batch_agent(ScriptedPort(route='AMERICAN_LOGNORMAL_TREE'), *inputs())
        self.assertEqual(r['replay']['status'], 'PARTIAL')
        failed = r['replay']['scenarios']['UP']
        self.assertEqual(failed['status'], 'SUSPENDED')
        self.assertIn('对账', failed['issue'])
        self.assertNotIn('days', failed)
        self.assertIn('days', r['replay']['scenarios']['DOWN'])
