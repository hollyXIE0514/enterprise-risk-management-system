import json
import unittest
from pathlib import Path

from backend.app.derivative.simulation_assumptions import freeze_assumptions, build_exposure_input, assess_simulation_exposure


FIXTURE = json.loads((Path(__file__).resolve().parents[2] / '仿真数据' / '单企业业务基线.json').read_text(encoding='utf-8'))
FIXTURE['simulation_option_quotes'] = json.loads((Path(__file__).resolve().parents[2] / '仿真数据' / '共享补充数据' / '美式期货看涨测试报价_v1.json').read_text(encoding='utf-8'))
RAW = {'purchase_tonnes': 90, 'fixed_purchase_tonnes': 20, 'sale_tonnes': 50,
       'sale_pass_through': 0.4, 'existing_future_tonnes': 10,
       'premium_budget_cny': 300000, 'liquidity_budget_cny': 1000000,
       'unit': 'tonne', 'objective': 'LIMIT_PURCHASE_COST'}


class AssumptionTests(unittest.TestCase):
    def freeze(self, raw=RAW):
        return freeze_assumptions(raw, FIXTURE, prompt_version='1', response_id='scripted-1')

    def test_fixed_llm_response_reproduces_40_tonne_oracle(self):
        f = self.freeze()
        bundle = build_exposure_input(f)
        result = assess_simulation_exposure(f)
        self.assertEqual(bundle['generation_id'], f.generation_id)
        self.assertEqual(result['status'], 'TEST_DETERMINED')
        self.assertAlmostEqual(result['residual_tonnes'], 40)
        self.assertEqual(f.provenance['purchase_tonnes']['status'], 'AI_ASSUMPTION')
        self.assertEqual(f.classification, 'SYNTHETIC_TEST_ONLY')

    def test_changed_quantity_uses_new_hash_and_independent_identity(self):
        changed = dict(RAW, purchase_tonnes=100, sale_pass_through=0.2)
        f = self.freeze(changed)
        self.assertNotEqual(f.input_hash, self.freeze().input_hash)
        result = assess_simulation_exposure(f)
        self.assertAlmostEqual(result['residual_tonnes'], (100 - 20) - 50 * .2 - 10)

    def test_market_quote_in_llm_assumptions_rejected(self):
        with self.assertRaises(ValueError):
            self.freeze(dict(RAW, future_price=100000))

    def test_missing_budget_or_unit_rejected(self):
        for field in ('premium_budget_cny', 'unit'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                raw = dict(RAW)
                raw.pop(field)
                self.freeze(raw)

    def test_frozen_generation_cannot_be_mutated_in_place(self):
        f = self.freeze()
        with self.assertRaises(TypeError):
            f.assumptions['purchase_tonnes'] = 1
        separate = f.fixture
        separate['input_bundle']['market_snapshots'][0]['quotes'][0]['fields']['price_or_volatility']['value'] = 1
        self.assertEqual(f.fixture['input_bundle']['market_snapshots'][0]['quotes'][0]['fields']['price_or_volatility']['value'], 100000)

    def test_upward_purchase_risk_requires_positive_residual(self):
        with self.assertRaises(ValueError):
            self.freeze(dict(RAW, sale_tonnes=500))
