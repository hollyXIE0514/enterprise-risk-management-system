import unittest
from backend.tests.test_derivative_simulation_assumptions import FIXTURE, RAW
from backend.tests.test_derivative_simulation_candidates import FUTURE, CALL
from backend.app.derivative.simulation_runner import run_simulation
from backend.app.derivative.simulation_output import build_test_output


class Port:
    def __init__(self, final='C1'):
        self.calls = []
        self.final = final

    def complete_json(self, stage, payload):
        self.calls.append((stage, payload))
        if stage == 'ASSUMPTIONS':
            return {'assumptions': RAW}
        if stage == 'CANDIDATES':
            return {'candidates': [FUTURE, CALL]}
        chosen = payload['evaluations']['candidates'][self.final]
        peer_id = 'F1' if self.final == 'C1' else 'C1'
        peer = payload['evaluations']['candidates'].get(peer_id)
        key = 'UP.enterprise_cashflow_cny'
        return {'candidate_id': self.final, 'input_hash': payload['input_hash'],
                'scenario_set_hash': payload['scenario_set_hash'],
                'cited_metrics': {self.final: {key: chosen['metrics'][key]},
                                  **({peer_id: {key: peer['metrics'][key]}} if peer else {})},
                'tradeoff': 'Accept premium to limit upside purchase cost.'}


class RunnerTests(unittest.TestCase):
    def test_complete_scripted_path(self):
        p = Port()
        run = run_simulation(p, FIXTURE)
        self.assertEqual(run.status, 'TEST_COMPLETE')
        self.assertEqual([x[0] for x in p.calls], ['ASSUMPTIONS', 'CANDIDATES', 'SELECTION'])
        self.assertEqual(p.calls[1][1]['synthetic_option_quotes'][0]['quoted_quantity_tonnes'], 100)
        for stage, payload in p.calls[:2]:
            self.assertNotIn('scenario_set', str(payload))
            self.assertNotIn('enterprise_cashflow_cny', str(payload))
        self.assertEqual(run.option_value.status, 'TEST_CHECKED')
        self.assertEqual(run.selection.candidate_id, 'C1')
        out = build_test_output(run)
        self.assertEqual(set(out['selection']['cited_metrics']), {'C1', 'F1'})
        self.assertEqual(set(out['llm_response_ids']), {'ASSUMPTIONS', 'CANDIDATES', 'SELECTION'})
        self.assertEqual(out['classification'], 'SYNTHETIC_TEST_ONLY')
        self.assertEqual(out['test_contract_draft']['legs'][0]['product'], 'AMERICAN_CALL')
        leg = out['test_contract_draft']['legs'][0]
        for key in ('expiry', 'exercise_style', 'resulting_position', 'settlement_rule',
                    'premium_paid_cny', 'fee_cny', 'rule_reference'):
            self.assertIn(key, leg)
        self.assertEqual(out['formal_bundle']['status'], 'SUSPENDED')
        self.assertNotIn('QUANTIFIED', str(out['formal_bundle']))

    def test_stale_choice_suspends(self):
        class Stale(Port):
            def complete_json(self, stage, payload):
                result = super().complete_json(stage, payload)
                if stage == 'SELECTION':
                    result['input_hash'] = 'stale'
                return result
        self.assertEqual(run_simulation(Stale(), FIXTURE).status, 'SUSPENDED')

    def test_futures_choice_can_win_after_option_is_priced(self):
        run = run_simulation(Port('F1'), FIXTURE)
        self.assertEqual(run.status, 'TEST_COMPLETE')
        self.assertEqual(run.option_value.status, 'TEST_CHECKED')
        self.assertEqual(run.selection.candidate_id, 'F1')

    def test_missing_valid_option_suspends(self):
        class BadOption(Port):
            def complete_json(self, stage, payload):
                result = super().complete_json(stage, payload)
                if stage == 'CANDIDATES':
                    result['candidates'][1] = dict(CALL, premium_quote_id='FAKE')
                return result
        self.assertEqual(run_simulation(BadOption('F1'), FIXTURE).status, 'SUSPENDED')

    def test_rejected_second_product_does_not_count_as_comparison(self):
        class BadFuture(Port):
            def complete_json(self, stage, payload):
                if stage == 'SELECTION':
                    return {'candidate_id': 'C1', 'input_hash': payload['input_hash'],
                            'scenario_set_hash': payload['scenario_set_hash'],
                            'cited_metrics': {}, 'tradeoff': 'Only one candidate'}
                result = super().complete_json(stage, payload)
                if stage == 'CANDIDATES':
                    result['candidates'][0] = dict(FUTURE, quote_id='FAKE')
                return result
        self.assertEqual(run_simulation(BadFuture(), FIXTURE).status, 'SUSPENDED')

    def test_two_distinct_calls_are_both_priced(self):
        class TwoCalls(Port):
            def complete_json(self, stage, payload):
                if stage == 'CANDIDATES':
                    return {'candidates': [CALL, dict(CALL, candidate_id='C2', quantity_tonnes=10)]}
                if stage == 'SELECTION':
                    a = payload['evaluations']['candidates']
                    key = 'UP.enterprise_cashflow_cny'
                    return {'candidate_id': 'C1', 'input_hash': payload['input_hash'],
                            'scenario_set_hash': payload['scenario_set_hash'],
                            'cited_metrics': {k: {key: v['metrics'][key]} for k, v in a.items()},
                            'tradeoff': 'The larger call costs more premium but protects more tonnes.'}
                return super().complete_json(stage, payload)
        run = run_simulation(TwoCalls(), FIXTURE)
        self.assertEqual(run.status, 'TEST_COMPLETE')
        self.assertEqual({v.candidate_id for v in run.option_values}, {'C1', 'C2'})

    def test_fixture_change_after_freeze_is_rejected(self):
        import copy
        fixture = copy.deepcopy(FIXTURE)
        class Mutator(Port):
            def complete_json(self, stage, payload):
                if stage == 'CANDIDATES':
                    fixture['scenario_set']['scenarios'][0]['future_cny_per_tonne'] = 1
                return super().complete_json(stage, payload)
        with self.assertRaises(ValueError):
            run_simulation(Mutator(), fixture)

    def test_candidate_rejection_gets_one_semantic_revision(self):
        class Revised(Port):
            def __init__(self):
                super().__init__()
                self.candidate_attempts = 0
            def complete_json(self, stage, payload):
                if stage == 'CANDIDATES':
                    self.candidate_attempts += 1
                    if self.candidate_attempts == 1:
                        self.calls.append((stage, payload))
                        return {'candidates': [FUTURE, dict(CALL, premium_quote_id='FAKE')]}
                return super().complete_json(stage, payload)
        port = Revised()
        run = run_simulation(port, FIXTURE)
        self.assertEqual(run.status, 'TEST_COMPLETE')
        self.assertEqual(port.candidate_attempts, 2)

    def test_over_budget_future_kept_as_rejected_and_option_selected_against_baseline(self):
        class BaselineChoice(Port):
            def complete_json(self, stage, payload):
                if stage == 'CANDIDATES':
                    self.calls.append((stage, payload))
                    return {'candidates': [dict(FUTURE, quantity_tonnes=40), CALL]}
                if stage == 'SELECTION':
                    self.calls.append((stage, payload))
                    key = 'UP.enterprise_cashflow_cny'
                    call = payload['evaluations']['candidates']['C1']
                    return {'candidate_id': 'C1', 'input_hash': payload['input_hash'],
                            'scenario_set_hash': payload['scenario_set_hash'],
                            'cited_metrics': {'C1': {key: call['metrics'][key]},
                                              'BASELINE': {key: payload['baseline_metrics'][key]}},
                            'tradeoff': 'Pay premium for upside protection while avoiding future margin stress.'}
                return super().complete_json(stage, payload)
        run = run_simulation(BaselineChoice(), FIXTURE)
        self.assertEqual(run.status, 'TEST_COMPLETE')
        self.assertEqual(run.selection.comparison_mode, 'BASELINE_COMPARISON')
        self.assertEqual(run.evaluations.candidates['F1']['issues'], ['liquidity_budget_exceeded'])
        self.assertEqual(run.option_value.status, 'TEST_CHECKED')

    def test_baseline_can_win_after_checked_option_and_rejected_future(self):
        class BaselineWins(Port):
            def complete_json(self, stage, payload):
                if stage == 'CANDIDATES':
                    return {'candidates': [dict(FUTURE, quantity_tonnes=40), CALL]}
                if stage == 'SELECTION':
                    key = 'UP.enterprise_cashflow_cny'
                    call = payload['evaluations']['candidates']['C1']
                    return {'candidate_id': 'BASELINE', 'input_hash': payload['input_hash'],
                            'scenario_set_hash': payload['scenario_set_hash'],
                            'cited_metrics': {'C1': {key: call['metrics'][key]},
                                              'BASELINE': {key: payload['baseline_metrics'][key]}},
                            'tradeoff': 'Avoid premium now while accepting rising-price risk.'}
                return super().complete_json(stage, payload)
        run = run_simulation(BaselineWins(), FIXTURE)
        self.assertEqual(run.status, 'TEST_COMPLETE')
        self.assertEqual(run.selection.candidate_id, 'BASELINE')
        self.assertIsNone(build_test_output(run)['test_contract_draft'])

    def test_future_rejected_for_initial_margin_still_counts_as_proposed_alternative(self):
        class InitialMarginChoice(Port):
            def complete_json(self, stage, payload):
                if stage == 'ASSUMPTIONS':
                    return {'assumptions': dict(RAW, liquidity_budget_cny=200000)}
                if stage == 'SELECTION':
                    key = 'UP.enterprise_cashflow_cny'
                    call = payload['evaluations']['candidates']['C1']
                    return {'candidate_id': 'C1', 'input_hash': payload['input_hash'],
                            'scenario_set_hash': payload['scenario_set_hash'],
                            'cited_metrics': {'C1': {key: call['metrics'][key]},
                                              'BASELINE': {key: payload['baseline_metrics'][key]}},
                            'tradeoff': 'Pay premium for protection; future margin exceeds the budget.'}
                return super().complete_json(stage, payload)
        run = run_simulation(InitialMarginChoice(), FIXTURE)
        self.assertEqual(run.status, 'TEST_COMPLETE')
        self.assertEqual(run.decisions[0].issues, ('margin_budget_exceeded',))
        self.assertFalse(run.evaluations.candidates['F1']['eligible'])
