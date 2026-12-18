import json
from pathlib import Path
import unittest

from backend.app.derivative.simulation_batch_agent import _candidate_catalog, run_batch_agent
from backend.app.derivative.simulation_batch_example import prepare_batch_example
from backend.app.derivative.simulation_transparency import show_batch_result
from backend.tests.test_derivative_batch_agent import ScriptedPort, inputs
from backend.tests.test_derivative_batch_example import DATA


class BatchTransparencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = json.loads((DATA / 'lithium_carbonate_market_risk_pilot_v1.json').read_bytes())
        cls.result = run_batch_agent(ScriptedPort(), *inputs(), market_risk_inputs=dict(source, path_count=20))
        assert cls.result['status'] == 'EXAMPLE_COMPLETE', cls.result.get('issues')
        assert cls.result['market_risk_pilot']['status'] == 'COMPLETE', cls.result['market_risk_pilot']

    def render(self, choices=None, result=None):
        messages = []
        answers = iter(choices or ())
        show_batch_result(self.result if result is None else result, Path('runtime') / 'case-run',
                          ask=None if choices is None else lambda prompt: next(answers), say=messages.append)
        return '\n'.join(messages)

    def test_summary_can_exit_without_printing_details(self):
        for choices in (None, ['0']):
            with self.subTest(choices=choices):
                text = self.render(choices)
                self.assertIn('case-run', text)
                self.assertIn('250 吨', text)
                self.assertIn('18 个衍生品方案', text)
                self.assertIn('固定压力首选', text)
                self.assertIn('GARCH＋FHS 首选', text)
                self.assertIn('合约审查：通过', text)
                self.assertNotIn('预算阈值', text)
                self.assertNotIn('SYN_BATCH_BARRIER_CALL_20300607', text)

    def test_inputs_show_frozen_values_sources_and_quote_terms(self):
        result = {**self.result, 'overrides': {'premium_budget_cny': 123}, 'api_key': 'private-key'}
        text = self.render(['1', '1', '0'], result)
        self.assertIn('采购量：400 吨', text)
        self.assertIn('单批看涨示例输入_v1.json', text)
        self.assertIn('命令行覆盖', text)
        self.assertIn('仿真商品净支出预算阈值：27,000,000.00 元', text)
        self.assertIn('历史冲击：4 对', text)
        self.assertIn('SYN_BATCH_BARRIER_CALL_20300607', text)
        self.assertIn('敲入价 112,000.00 元/吨', text)
        self.assertNotIn('private-key', text)

    def test_selection_risks_and_exposure_can_be_traced_in_one_session(self):
        text = self.render(['2', '1', '2', '1', '4', '2', '1', '5', '3', '4', '5', '0', '0'])
        self.assertIn('同覆盖量备选', text)
        self.assertIn('场外碳酸锂亚式看涨期权', text)
        self.assertIn('400 − 50 − 100 × 50% − 50 = 250 吨', text)
        self.assertIn('均未达到', text)
        self.assertIn('衍生品结算额：0.00 元', text)
        self.assertIn('衍生品结算额：800,000.00 元', text)
        self.assertIn('企业采购现金流', text)
        self.assertIn('已有套保现金流', text)
        self.assertIn('资金预算限制为 25 吨', text)
        self.assertIn('报价容量 100 吨', text)
        self.assertIn('引用指标已通过代码核对', text)
        self.assertIn('金额比较容差 0.01 元', text)
        self.assertIn('合约审查沿用每类产品一份提案', text)

    def test_invalid_optional_quotes_do_not_break_the_input_screen(self):
        base, spec = inputs()
        spec['path_option_quote_set']['quotes'].extend([None, {'quote_id': 'INVALID_QUOTE',
            'product': 'OTC_ASIAN_CALL', 'premium_cny_per_tonne': 'invalid', 'observation_dates': [3]}])
        frozen, fixture, result = prepare_batch_example(base, spec)
        result['candidate_catalog'], result['excluded_products'] = _candidate_catalog(frozen, fixture, result)
        text = self.render(['1', '1', '0'], result)
        self.assertIn('SYN_BATCH_BARRIER_CALL_20300607', text)
        self.assertNotIn('INVALID_QUOTE', text)

    def test_display_denied_quote_is_neither_saved_nor_printed(self):
        base, spec = inputs()
        spec['path_option_quote_set']['source_and_permission']['display'] = False
        quote_id = spec['path_option_quote_set']['quotes'][0]['quote_id']
        frozen, fixture, result = prepare_batch_example(base, spec)
        result['candidate_catalog'], result['excluded_products'] = _candidate_catalog(frozen, fixture, result)
        text = self.render(['1', '1', '2', '4', '0', '0'], result)
        self.assertNotIn(quote_id, text)
        self.assertNotIn(quote_id, json.dumps(result))
        self.assertIn('未进入候选', text)

    def test_fractional_sale_pass_through_is_reproducible(self):
        base, spec = inputs()
        spec['assumptions']['sale_pass_through'] = .505
        _, _, result = prepare_batch_example(base, spec)
        text = self.render(['1', '0', '2', '3', '0', '0'], result)
        self.assertIn('售价联动：50.5%', text)
        self.assertIn('400 − 50 − 100 × 50.5% − 50 = 249.5 吨', text)

    def test_model_worst_observation_can_be_opened(self):
        text = self.render(['2', '2', '1', '6', '0', '0'])
        self.assertIn('模型情景 · 商品净支出最高', text)
        self.assertIn('企业点价', text)
        self.assertIn('模拟期货结算价', text)
        self.assertIn('企业采购现金流：-', text)

    def test_barrier_description_respects_strict_upper_knock_out(self):
        raw = self.result['market_risk_pilot']
        winner = raw['control_candidate_id']
        terms = {**raw['candidate_terms'][winner], 'barrier_type': 'UP_OUT', 'touch_rule': 'STRICT_BEYOND'}
        pilot = {**raw, 'candidate_terms': {**raw['candidate_terms'], winner: terms}}
        text = self.render(['2', '1', '2', '1', '4', '0', '0'], {**self.result, 'market_risk_pilot': pilot})
        self.assertIn('敲出价 112,000.00 元/吨', text)
        self.assertIn('均未高于 112,000.00 元/吨', text)

    def test_nonpilot_and_suspended_results_explain_available_output(self):
        original = {key: value for key, value in self.result.items() if key != 'market_risk_pilot'}
        self.assertIn('价格模型：未运行', self.render(None, original))
        stopped = {**original, 'status': 'EXAMPLE_SUSPENDED', 'contract': None, 'review': None,
                   'issues': ['缺少有效报价'], 'market_risk_pilot': {'status': 'SUSPENDED', 'issue': '路径日期缺失'}}
        text = self.render(['2', '5', '0', '0'], stopped)
        self.assertIn('路径日期缺失', text)
        self.assertIn('缺少有效报价', text)
        self.assertNotIn('示例合约.md', text)
