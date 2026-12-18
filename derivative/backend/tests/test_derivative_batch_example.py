import json
import unittest
from pathlib import Path

from backend.app.derivative.simulation_batch_example import run_batch_example, render_example_contract


DATA = Path(__file__).resolve().parents[2] / '仿真数据'


def inputs():
    return tuple(json.loads((DATA / name).read_text(encoding='utf-8')) for name in
                 ('单企业业务基线.json', '单批看涨示例输入_v1.json'))


class BatchExampleTests(unittest.TestCase):
    def test_example_binds_one_batch_and_reconciles_cashflows(self):
        result = run_batch_example(*inputs())
        contract = result['contract']
        self.assertEqual(result['status'], 'EXAMPLE_COMPLETE')
        self.assertEqual(contract['quantity_tonnes'], 100)
        self.assertEqual(contract['expiry'], result['batch']['pricing_date'])
        self.assertEqual(contract['exercise_style'], 'AMERICAN')
        self.assertEqual(contract['premium_paid_cny'], 600000)
        self.assertEqual(result['coverage']['residual_tonnes'], 250)
        self.assertEqual(result['coverage']['uncovered_tonnes'], 150)
        self.assertEqual(result['coverage']['coverage_ratio'], .4)
        self.assertEqual(result['coverage']['limiting_constraints'], ['quote_capacity'])
        self.assertGreater(result['valuation']['model_price_per_tonne'], 0)
        rows = result['scenarios']
        self.assertAlmostEqual(rows['UP']['cashflow_improvement_cny'], 1123342.11, places=2)
        self.assertAlmostEqual(rows['DOWN']['cashflow_improvement_cny'], -612921.62, places=2)
        self.assertFalse(contract['executable'])
        markdown = render_example_contract(result)
        self.assertIn('部分覆盖', markdown)
        self.assertIn('40.00%', markdown)
        self.assertIn('1,123,342.11', markdown)
        self.assertIn('12,121.62', markdown)

    def test_cut_all_paths_at_fixing_before_freezing_scenarios(self):
        base, spec = inputs()
        up = next(row for row in base['scenario_set']['scenarios'] if row['scenario_id'] == 'UP')
        result = run_batch_example(base, spec)
        point = spec['batch']['pricing_date']
        for row in result['scenario_inputs']:
            self.assertEqual(row['pricing_date'], point)
            self.assertEqual(row['exercise_price_path'][-1]['date'], point)
            self.assertEqual(row['future_path_cny_per_tonne'],
                             [price['future_cny_per_tonne'] for price in row['exercise_price_path']])
            self.assertEqual(row['future_cny_per_tonne'], row['future_path_cny_per_tonne'][-1])
        self.assertEqual(up['exercise_price_path'][-1]['date'], '2030-07-01')
        self.assertEqual(up['future_cny_per_tonne'], 120000)

    def test_rejects_missing_duplicate_or_invalid_fixing_observation(self):
        for issue in ('missing', 'duplicate', 'invalid_price'):
            with self.subTest(issue=issue):
                base, spec = inputs()
                rows = base['scenario_set']['scenarios'][1]['exercise_price_path']
                index = next(i for i, row in enumerate(rows) if row['date'] == spec['batch']['pricing_date'])
                if issue == 'missing':
                    rows.pop(index)
                elif issue == 'duplicate':
                    rows.insert(index, dict(rows[index]))
                else:
                    rows[index]['future_cny_per_tonne'] = 0
                with self.assertRaisesRegex(ValueError, '情景.*(点价日|路径)'):
                    run_batch_example(base, spec)

    def test_budget_and_requested_quantity_recompute_the_example(self):
        base, spec = inputs()
        normal = run_batch_example(base, spec)
        smaller = run_batch_example(base, spec, requested_tonnes=60, premium_budget_cny=60000)
        self.assertEqual(smaller['contract']['quantity_tonnes'], 10)
        self.assertEqual(smaller['contract']['premium_paid_cny'], 60000)
        self.assertEqual(smaller['coverage']['uncovered_tonnes'], 240)
        self.assertEqual(smaller['coverage']['limiting_constraints'], ['premium_budget'])
        self.assertNotEqual(smaller['input_hash'], normal['input_hash'])
        self.assertAlmostEqual(smaller['scenarios']['UP']['cashflow_improvement_cny'],
                               normal['scenarios']['UP']['cashflow_improvement_cny'] / 10)

    def test_liquidity_cap_and_insufficient_budget(self):
        base, spec = inputs()
        capped = run_batch_example(base, spec, liquidity_budget_cny=61000)
        self.assertEqual(capped['contract']['quantity_tonnes'], 9)
        self.assertEqual(capped['coverage']['limiting_constraints'], ['liquidity_budget'])
        stopped = run_batch_example(base, spec, premium_budget_cny=5999)
        self.assertEqual(stopped['status'], 'EXAMPLE_SUSPENDED')
        self.assertIsNone(stopped['contract'])

    def test_rejects_point_date_or_underlying_mismatch(self):
        changes = {'pricing_date': '2030-06-04', 'underlying_quote_id': 'OTHER'}
        for field, value in changes.items():
            with self.subTest(field=field):
                base, spec = inputs()
                spec['batch'][field] = value
                with self.assertRaises(ValueError):
                    run_batch_example(base, spec)

    def test_missing_stress_scenario_cannot_produce_complete_example(self):
        base, spec = inputs()
        scenarios = base['scenario_set']['scenarios']
        base['scenario_set']['scenarios'] = [s for s in scenarios if s['scenario_id'] != 'DOWN']
        with self.assertRaisesRegex(ValueError, '情景'):
            run_batch_example(base, spec)
