from datetime import date
import json
from pathlib import Path
import runpy
import unittest

from backend.app.derivative.simulation_multibatch import run_multibatch
from backend.app.derivative.simulation_riskcase import build_riskcase_case


ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / '仿真数据' / '湖南裕能业务原型_v2.json'


class RiskCaseSimulationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = json.loads(BASE.read_bytes())
        cls.case = build_riskcase_case(cls.template, ROOT / 'RiskCase_data')

    def test_uses_observed_market_and_retains_synthetic_business_with_provenance(self):
        case = self.case
        self.assertEqual(case['classification'], 'SYNTHETIC_TEST_ONLY')
        self.assertEqual(case['data_basis'], 'RISKCASE_MARKET_SYNTHETIC_BUSINESS')
        observed = case['observed_market']
        self.assertEqual(observed['snapshot_date'], '2026-06-22')
        self.assertGreaterEqual(len(observed['calibration']['paired_residuals']), 250)
        self.assertEqual(case['business']['reference_spot_cny_per_tonne'], observed['spot']['value'])
        self.assertNotEqual(case['business']['reference_spot_cny_per_tonne'], 100000)
        self.assertEqual(case['quotes']['discount_rate_curve']['30'], observed['rates']['30']['value'] / 100)
        self.assertEqual(case['quotes']['implied_volatility'], self.template['quotes']['implied_volatility'])
        self.assertEqual(sum(batch['tonnes'] for batch in case['business']['batches']), 100)
        self.assertIn('out_of_scope', case['synthetic_inputs'])

    def test_observations_after_asof_only_appear_in_replay(self):
        as_of = date.fromisoformat(self.case['as_of'])
        observed = self.case['observed_market']
        self.assertTrue(all(date.fromisoformat(row['date']) <= as_of
                            for row in observed['calibration']['paired_residuals']))
        self.assertTrue(all(date.fromisoformat(day) > as_of for day in observed['replay']))
        case = {**self.case, 'market': {**self.case['market'], 'path_count': 100}}
        result = run_multibatch(case)
        profile = result['profiles']['BASE']
        self.assertEqual(profile['historical_proxy_replay']['status'], 'COMPLETE')
        self.assertGreater(len(profile['ranking']), 1)
        self.assertEqual(profile['residual_tonnes'], {'2026-07-10': 50, '2026-08-12': -45})
        replay = observed['replay']
        first_day = next(iter(replay))
        changed_replay = {**replay, first_day: {**replay[first_day], 'spot': replay[first_day]['spot'] * 2}}
        changed_case = {**case, 'observed_market': {**observed, 'replay': changed_replay}}
        revised = run_multibatch(changed_case)
        self.assertEqual(result['path_hashes'], revised['path_hashes'])
        self.assertEqual(profile['ranking'], revised['profiles']['BASE']['ranking'])
        self.assertNotEqual(profile['historical_proxy_replay'], revised['profiles']['BASE']['historical_proxy_replay'])

    def test_contract_greeks_reconcile_and_replay_audits_cashflow(self):
        events = []
        result = run_multibatch(self.case, progress=lambda *event: events.append(event))
        profile = result['profiles']['BASE']
        contract = profile['selected_contract']
        self.assertEqual(contract['candidate_id'], profile['ranking'][0])
        self.assertEqual([leg['side'] for leg in contract['legs']], ['LONG', 'LONG', 'SHORT'])
        self.assertEqual([leg['quantity_tonnes'] for leg in contract['legs']], [50, 22, 22])
        self.assertEqual(profile['sensitive_scenarios'], ['DOWN_THEN_UP'])
        # When every remaining contribution is positive, loss is zero.
        # The simpler single call wins the tie instead of maximizing the surplus.
        probe = profile['leave_one_out']['DOWN_THEN_UP']
        self.assertEqual(probe, 'SYN_LC_202609:AMERICAN_CALL:1:22')
        collar = 'SYN_LC_202609:OTC_COLLAR:1:22'
        for key in (probe, collar):
            values = profile['candidates'][key]['stress_contributions_cny']
            self.assertGreater(min(v for s, v in values.items() if s != 'DOWN_THEN_UP'), 0)
        self.assertEqual([leg['side'] for leg in contract['legs'][-2:]], ['LONG', 'SHORT'])
        self.assertEqual(profile['candidates'][collar]['liquidity_over_budget_frequency'], 0.07)
        self.assertEqual(profile['candidates'][collar]['risk_status'], 'REVIEW')
        self.assertIsNone(profile['adopted_id'])
        self.assertIsNone(profile['conditional_id'])
        self.assertEqual(set(profile['replays']), set(profile['comparison_ids']))
        self.assertEqual(contract['greeks']['status'], 'COMPLETE')
        self.assertEqual(set(contract['greeks']['position']), {'delta', 'gamma', 'vega', 'theta', 'rho'})
        for key, metric in contract['greeks']['position'].items():
            self.assertAlmostEqual(metric['value'], sum(leg['greeks'][key]['position'] for leg in contract['legs']))
        replay = profile['historical_proxy_replay']
        days = replay['daily']
        self.assertEqual([row['date'] for row in days], result['dates'])
        self.assertAlmostEqual(days[-1]['cumulative_incremental_net_pnl_cny'], replay['incremental_net_pnl_cny'])
        self.assertAlmostEqual(days[-1]['cumulative_baseline_contribution_cny'], replay['baseline_contribution_cny'])
        self.assertAlmostEqual(max(row['liquidity_cny'] for row in days), replay['peak_liquidity_cny'])
        self.assertEqual([name for name, status, _ in events if status == 'DONE'],
                         ['EXPOSURE', 'PATHS', 'QUOTES', 'RANK', 'CONTRACT', 'REPLAY'])

        cli = runpy.run_path(str(BASE.with_name('run_multibatch_example.py')), run_name='test_results_layout')
        summary = '\n'.join(cli['_summary'](result))
        outputs = '\n'.join(cli['_outputs'](result))
        comparison = '\n'.join(cli['_candidate_comparison'](result))
        final = '展示方案｜防跌 2026-08 场外障碍看跌 50 吨 ＋ 场外防涨领口 22 吨'
        self.assertIn(final, summary)
        self.assertIn('买入看涨期权 22 吨', summary)
        self.assertIn('卖出看跌期权 22 吨', summary)
        self.assertEqual(result['market_model']['method'], 'GARCH_1_1_PAIRED_HISTORICAL_FHS')
        self.assertEqual(result['market_model']['path_counts'], {'DECISION': 800, 'RESAMPLED_HISTORY': 800})
        self.assertIn('补充风险评估', summary)
        self.assertIn('配对过滤历史模拟（FHS）', summary)
        self.assertIn('2026-06-22 至 2026-08-12', summary)
        self.assertNotIn('用于选品', summary)
        self.assertIn('不参与排序', summary)
        self.assertIn('主力连续收盘价', summary)
        self.assertNotIn('亚式看跌', summary + outputs)
        self.assertIn('障碍看跌', summary + outputs)
        self.assertIn('| 控制极端亏损 |', comparison)
        self.assertIn('| 降低资金峰值 |', comparison)
        self.assertIn('| 敏感性对照 |', comparison)
        self.assertIn('| 比较基准 |', comparison)

    def test_input_and_candidates_are_shown_only_when_requested(self):
        cli = runpy.run_path(str(BASE.with_name('run_multibatch_example.py')), run_name='test_input_choice')
        lines = []
        cli['show_detail_choice']('输入数据表', '候选比较表', ask=lambda _: '0', say=lines.append)
        self.assertEqual(lines, [])
        answers = iter(['3', '2', '1', '0'])
        cli['show_detail_choice']('输入数据表', '候选比较表', ask=lambda _: next(answers), say=lines.append)
        self.assertEqual(lines, ['请输入 0、1 或 2。', '候选比较表', '输入数据表'])


if __name__ == '__main__':
    unittest.main()
