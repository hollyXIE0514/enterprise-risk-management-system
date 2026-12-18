import json
import unittest
from unittest.mock import patch

from backend.app.derivative.simulation_batch_agent import run_batch_agent
from backend.app.derivative.simulation_batch_example import render_example_contract
from backend.tests.test_derivative_batch_example import DATA, inputs as load_inputs


def inputs():
    """Keep key fixture observations for fast orchestration tests."""
    base, spec = load_inputs()
    for scenario in base['scenario_set']['scenarios']:
        path = scenario['exercise_price_path']
        keep = {path[0]['date'], '2030-04-01', spec['batch']['pricing_date'], path[-1]['date']}
        keep.update(day for q in spec.get('path_option_quote_set', {}).get('quotes', [])
                    for day in q['observation_dates'])
        scenario['exercise_price_path'] = [row for row in path if row['date'] in keep]
    return base, spec


class ScriptedPort:
    model = 'test-model'

    def __init__(self, selected='AMERICAN_CALL', route='AMERICAN_LOGNORMAL_FD', offer_index=0,
                 offer_product='AMERICAN_CALL'):
        self.selected = selected
        self.route = route
        self.offer_index = offer_index
        self.offer_product = offer_product
        self.calls = []
        self.last_response_id = None

    def complete_json(self, stage, payload):
        self.calls.append((stage, payload))
        self.last_response_id = f'response-{len(self.calls)}'
        if stage == 'BATCH_PROPOSALS':
            candidates = []
            for product in payload['available_products']:
                code = product['product']
                offer = product['offers'][self.offer_index if code == self.offer_product else 0]
                candidates.append({'product': code, 'offer_id': offer['offer_id'],
                    'quantity_tonnes': offer['max_quantity_tonnes'], 'terms': dict(offer['terms']),
                    'protection_end_date': offer['protection_end_date'],
                    'pricing_model_id': self.route if code == 'AMERICAN_CALL' else product['pricing_models'][0]['id'],
                    'design_reason': '按已给出的基准和期限保护待点价采购。'})
            return {'candidates': candidates}
        peer = 'FUTURE' if self.selected == 'AMERICAN_CALL' else 'AMERICAN_CALL'
        eligible = payload['eligible']
        quote_gap = eligible[self.selected].get('cost_basis', {}).get('quote_minus_model_total_cny', 0)
        return {'candidate_id': self.selected, 'comparison_id': peer,
                'verdict': 'NO_TRADE' if self.selected == 'BASELINE' else 'APPROVE',
                'reviewed_terms': dict(eligible[self.selected]['review_terms']),
                'evidence': {self.selected: dict(eligible[self.selected]['metrics']),
                             peer: dict(eligible[peer]['metrics'])},
                'reason': '示例比较了两项候选的上涨保护和下跌情景资金成本。',
                'quote_tradeoff': '在权利金预算内，报价溢价换取更大的上涨保护并保留下跌收益。'
                                 if quote_gap > 0 else '',
                'remaining_risk': '部分敞口仍未覆盖，采购实际定价变化需重新测算。'}


class BatchAgentTests(unittest.TestCase):
    def test_same_inputs_call_both_model_stages_and_generate_a_complete_example(self):
        a, b = ScriptedPort(), ScriptedPort()
        events = []
        first = run_batch_agent(a, *inputs(), progress=lambda *event: events.append(event))
        second = run_batch_agent(b, *inputs())
        self.assertEqual(a.calls, b.calls)
        self.assertEqual([stage for stage, _ in a.calls], ['BATCH_PROPOSALS', 'BATCH_SELECTION'])
        self.assertEqual(first['input_hash'], second['input_hash'])
        self.assertEqual(first['status'], 'EXAMPLE_COMPLETE')
        self.assertEqual(first['contract']['pricing_model_id'], 'AMERICAN_LOGNORMAL_FD')
        self.assertEqual(first['pricing']['model_price_per_tonne'],
                         first['valuation']['independent_fd_price_per_tonne'])
        self.assertEqual(first['contract']['quantity_tonnes'], 100)
        self.assertEqual(first['llm']['response_ids']['BATCH_SELECTION'], 'response-2')
        self.assertEqual(first['review']['verdict'], 'APPROVE')
        self.assertEqual(first['review']['reviewed_terms']['protection_end_date'], first['contract']['expiry'])
        self.assertIn('design_reason', first['contract_designs']['AMERICAN_CALL'])
        self.assertIn('FUTURE', first['comparisons'])
        markdown = render_example_contract(first)
        self.assertIn('二叉树', markdown)
        self.assertIn('品种', markdown)
        self.assertIn('报价与理论价差额', markdown)
        self.assertIn('报价溢价换取更大的上涨保护', markdown)
        self.assertIn('希腊字母', markdown)
        self.assertIn('波动率上升 1 个百分点', markdown)
        self.assertTrue(any(event[0] == 'BATCH_SELECTION' for event in events))
        self.assertEqual(first['replay']['status'], 'COMPLETE')
        self.assertEqual(first['replay'], second['replay'])
        self.assertIn('合成行情回放', markdown)

    def test_american_greeks_follow_selected_pricer_and_scale_to_the_position(self):
        for route in ('AMERICAN_LOGNORMAL_TREE', 'AMERICAN_LOGNORMAL_FD'):
            with self.subTest(route=route):
                result = run_batch_agent(ScriptedPort(route=route), *inputs())
                greek = result['greeks']
                self.assertEqual(greek['status'], 'COMPLETE')
                self.assertEqual(greek['pricing_model_id'], route)
                self.assertEqual(greek['pricing_inputs']['forward'], 100000)
                self.assertAlmostEqual(greek['base_price_cny_per_tonne'], result['pricing']['model_price_per_tonne'])
                metrics = greek['metrics']
                self.assertEqual(set(metrics), {'delta', 'gamma', 'vega', 'theta', 'rho'})
                for metric in metrics.values():
                    self.assertEqual(metric['status'], 'CHECKED')
                    self.assertAlmostEqual(metric['position'], metric['per_tonne'] * 100)
                    self.assertIsNotNone(metric['reference_per_tonne'])
                self.assertAlmostEqual(metrics['delta']['position'], 51.8, delta=0.5)
                self.assertAlmostEqual(metrics['gamma']['position'], 3.0, delta=0.5)
                self.assertAlmostEqual(metrics['vega']['per_tonne'], 257, delta=4)
                self.assertAlmostEqual(metrics['theta']['per_tonne'], -15.8, delta=0.5)
                self.assertAlmostEqual(metrics['rho']['per_tonne'], -17.1, delta=0.7)

    def test_unstable_greek_is_withheld_and_contract_remains_available(self):
        from backend.app.derivative import simulation_batch_greeks
        price = simulation_batch_greeks.price_american_futures_call

        def shifted_ref(forward, strike, volatility, expiry_years, annual_rate, *, method):
            v = price(forward, strike, volatility, expiry_years, annual_rate, method=method)
            return v + 0.2 * (forward - 100000) if method == 'FD' else v

        with patch.object(simulation_batch_greeks, 'price_american_futures_call', side_effect=shifted_ref):
            result = run_batch_agent(ScriptedPort(route='AMERICAN_LOGNORMAL_TREE'), *inputs())
        self.assertEqual(result['status'], 'EXAMPLE_COMPLETE')
        self.assertEqual(result['greeks']['status'], 'PARTIAL')
        self.assertEqual(result['greeks']['metrics']['delta']['status'], 'UNSTABLE')
        self.assertIsNone(result['greeks']['metrics']['delta']['position'])
        self.assertIn('复核未通过', render_example_contract(result))

    def test_futures_funding_uses_only_the_common_dated_path_to_fixing(self):
        result = run_batch_agent(ScriptedPort(selected='FUTURE'), *inputs())
        down = next(row for row in result['scenario_inputs'] if row['scenario_id'] == 'DOWN')
        tonnes = result['contract']['quantity_tonnes']
        self.assertEqual(tonnes, 25)
        self.assertAlmostEqual(result['contract']['peak_liquidity_cny'],
                               tonnes * (12000 + 100000 - min(down['future_path_cny_per_tonne']) + 5))

    def test_above_model_quote_requires_a_business_explanation_with_code_costs(self):
        class NoQuoteExplanation(ScriptedPort):
            def complete_json(self, stage, payload):
                response = super().complete_json(stage, payload)
                if stage == 'BATCH_SELECTION':
                    response['quote_tradeoff'] = ''
                return response

        port = NoQuoteExplanation()
        result = run_batch_agent(port, *inputs())
        self.assertIsNone(result['contract'])
        self.assertIn('报价溢价', result['issues'][0])
        costs = port.calls[1][1]['eligible']['AMERICAN_CALL']['cost_basis']
        self.assertEqual(costs['fee_cny'], 800)
        self.assertAlmostEqual(costs['funding_cost_cny'], 12121.62, places=2)
        self.assertAlmostEqual(costs['quote_minus_model_total_cny'], (6000 - 5142.48683729752) * 100,
                               places=2)

    def test_contract_risk_facts_use_code_cost_instead_of_model_wording(self):
        class MisleadingRisk(ScriptedPort):
            def complete_json(self, stage, payload):
                response = super().complete_json(stage, payload)
                if stage == 'BATCH_SELECTION':
                    response['reason'] = '下跌时仅损失权利金。'
                    response['remaining_risk'] = '下跌时仅损失权利金。'
                return response

        result = run_batch_agent(MisleadingRisk(), *inputs())
        markdown = render_example_contract(result)
        self.assertNotIn('仅损失权利金', markdown)
        for value in ('600,000.00', '800.00', '12,121.62', '612,921.62'):
            self.assertIn(value, markdown)

    def test_futures_are_a_real_choice(self):
        result = run_batch_agent(ScriptedPort(selected='FUTURE'), *inputs())
        self.assertEqual(result['status'], 'EXAMPLE_COMPLETE')
        self.assertEqual(result['contract']['product'], 'FUTURE')
        self.assertEqual(result['contract']['pricing_model_id'], 'FUTURE_DAILY_SETTLEMENT')
        self.assertGreater(result['contract']['quantity_tonnes'], 0)
        self.assertLessEqual(result['contract']['peak_liquidity_cny'], 750000)
        self.assertIn('买入广期所碳酸锂期货', render_example_contract(result))
        self.assertEqual(result['greeks']['metrics']['delta']['position'], result['contract']['quantity_tonnes'])
        self.assertEqual(result['greeks']['metrics']['vega']['status'], 'NOT_APPLICABLE')
        self.assertIsNone(result['greeks']['metrics']['vega']['position'])

    def test_incompatible_model_cannot_produce_a_contract(self):
        result = run_batch_agent(ScriptedPort(route='BLACK76'), *inputs())
        self.assertEqual(result['status'], 'EXAMPLE_SUSPENDED')
        self.assertIsNone(result['contract'])

    def test_matching_collar_can_be_chosen_without_making_it_mandatory(self):
        base, spec = inputs()
        spec['collar_quote_set'] = json.loads((DATA / '共享补充数据' / '场外领口测试报价_v1.json')
                                              .read_text(encoding='utf-8'))
        spec['batch'].update(pricing_date='2030-07-01', pricing_window_end='2030-07-01')
        spec['option_quote_set']['quotes'][0]['expiry'] = '2030-07-01'
        result = run_batch_agent(ScriptedPort(selected='OTC_COLLAR'), base, spec)
        self.assertEqual(result['status'], 'EXAMPLE_COMPLETE')
        self.assertEqual(result['contract']['venue'], 'OTC')
        self.assertEqual({leg['position_side'] for leg in result['contract']['legs']}, {'LONG', 'SHORT'})
        self.assertIn('卖出看跌执行价', render_example_contract(result))
        greek = result['greeks']
        self.assertEqual(greek['status'], 'COMPLETE')
        for key, metric in greek['metrics'].items():
            self.assertAlmostEqual(metric['position'], sum(leg['position'][key] for leg in greek['legs']))
        self.assertTrue(all(leg['position']['delta'] > 0 for leg in greek['legs']))

    def test_model_can_select_no_new_hedge(self):
        result = run_batch_agent(ScriptedPort(selected='BASELINE'), *inputs())
        self.assertIsNone(result['contract'])
        self.assertEqual(result['selection']['candidate_id'], 'BASELINE')

    def test_model_can_choose_another_matched_strike(self):
        base, spec = inputs()
        first = spec['option_quote_set']['quotes'][0]
        spec['option_quote_set']['quotes'].append(dict(first, quote_id='SYN_ALT_CALL',
            strike_cny_per_tonne=105000, premium_cny_per_tonne=3900))
        result = run_batch_agent(ScriptedPort(offer_index=1), base, spec)
        self.assertEqual(result['status'], 'EXAMPLE_COMPLETE')
        self.assertEqual(result['contract']['strike_cny_per_tonne'], 105000)
        self.assertEqual(result['contract']['premium_paid_cny'], 390000)
        self.assertEqual(result['review']['reviewed_terms']['offer_id'], 'SYN_ALT_CALL')

    def test_mismatched_design_terms_never_reach_business_review(self):
        class WrongStrike(ScriptedPort):
            def complete_json(self, stage, payload):
                response = super().complete_json(stage, payload)
                if stage == 'BATCH_PROPOSALS':
                    response['candidates'][0]['terms']['strike_cny_per_tonne'] += 1000
                return response

        port = WrongStrike()
        result = run_batch_agent(port, *inputs())
        self.assertIsNone(result['contract'])
        self.assertEqual([name for name, _ in port.calls], ['BATCH_PROPOSALS', 'BATCH_PROPOSALS'])

    def test_wrong_metric_or_terms_in_review_prevent_contract(self):
        for mismatch in ('evidence', 'reviewed_terms'):
            with self.subTest(mismatch=mismatch):
                class WrongReview(ScriptedPort):
                    def complete_json(self, stage, payload):
                        response = super().complete_json(stage, payload)
                        if stage == 'BATCH_SELECTION':
                            if mismatch == 'evidence':
                                response['evidence'][self.selected]['peak_liquidity_cny'] += 1
                            else:
                                response['reviewed_terms']['protection_end_date'] = '2030-06-08'
                        return response

                result = run_batch_agent(WrongReview(), *inputs())
                self.assertEqual(result['status'], 'EXAMPLE_SUSPENDED')
                self.assertIsNone(result['contract'])

    def test_revision_verdict_preserves_review_without_generating_contract(self):
        class Revise(ScriptedPort):
            def complete_json(self, stage, payload):
                response = super().complete_json(stage, payload)
                if stage == 'BATCH_SELECTION':
                    response['verdict'] = 'REVISE'
                return response

        result = run_batch_agent(Revise(), *inputs())
        self.assertIsNone(result['contract'])
        self.assertEqual(result['review']['verdict'], 'REVISE')
