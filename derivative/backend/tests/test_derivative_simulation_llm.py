import unittest
from types import SimpleNamespace

from backend.app.derivative.simulation_llm import request_stage, OpenAiSimulationPort


class Scripted:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def complete_json(self, stage, payload):
        self.calls.append((stage, payload))
        return next(self.responses)


class LlmTests(unittest.TestCase):
    def test_zero_temperature_disables_thinking_on_official_flash_for_both_stages(self):
        calls = []

        def create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(id=f'resp-{len(calls)}', choices=[SimpleNamespace(
                message=SimpleNamespace(content='{}'))])

        client = SimpleNamespace(base_url='https://api.deepseek.com/v1/',
                                 chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        port = OpenAiSimulationPort(client, 'deepseek-flash', temperature=0)
        port.complete_json('BATCH_PROPOSALS', {})
        port.complete_json('BATCH_SELECTION', {})
        self.assertEqual(port.thinking_mode, 'disabled')
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertEqual(call['temperature'], 0)
            self.assertEqual(call['extra_body'], {'thinking': {'type': 'disabled'}})

    def test_provider_default_mode_is_used_outside_verified_configuration(self):
        calls = []

        def create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{}'))])

        for url, model, temperature in (
            ('https://example.test/v1', 'deepseek-flash', 0),
            ('https://api.deepseek.com', 'another-model', 0),
            ('https://api.deepseek.com', 'deepseek-flash', None),
        ):
            with self.subTest(url=url, model=model, temperature=temperature):
                client = SimpleNamespace(base_url=url, chat=SimpleNamespace(
                    completions=SimpleNamespace(create=create)))
                port = OpenAiSimulationPort(client, model, temperature=temperature)
                port.complete_json('BATCH_PROPOSALS', {})
                self.assertIsNone(port.thinking_mode)
                self.assertNotIn('extra_body', calls[-1])

    def test_verified_flash_mode_does_not_drop_temperature_on_provider_rejection(self):
        class UnsupportedTemperature(Exception):
            status_code = 400

        calls = []

        def create(**kwargs):
            calls.append(kwargs)
            raise UnsupportedTemperature('temperature not supported')

        client = SimpleNamespace(base_url='https://api.deepseek.com',
                                 chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        port = OpenAiSimulationPort(client, 'deepseek-flash', temperature=0)
        with self.assertRaises(UnsupportedTemperature):
            port.complete_json('BATCH_PROPOSALS', {})
        self.assertEqual(len(calls), 1)

    def test_batch_port_uses_low_temperature_and_retries_if_service_rejects_it(self):
        class UnsupportedTemperature(Exception):
            status_code = 400

        calls = []

        def create(**kwargs):
            calls.append(kwargs)
            if 'temperature' in kwargs:
                raise UnsupportedTemperature('temperature only the default value is supported')
            return SimpleNamespace(id='resp-2', choices=[SimpleNamespace(
                message=SimpleNamespace(content='{"candidates": []}'))])

        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        port = OpenAiSimulationPort(client, 'test-model', temperature=0)
        self.assertEqual(port.complete_json('BATCH_PROPOSALS', {}), {'candidates': []})
        self.assertEqual(calls[0]['temperature'], 0)
        self.assertNotIn('temperature', calls[1])
        self.assertFalse(port.temperature_supported)
        self.assertEqual(port.last_response_id, 'resp-2')

    def test_bounded_revision(self):
        p = Scripted([{'price': 42}, {'candidates': []}])
        self.assertEqual(request_stage(p, 'CANDIDATES', {'frozen': 'abc'}), {'candidates': []})
        self.assertEqual(len(p.calls), 2)

    def test_result_injection_suspends_after_one_revision(self):
        p = Scripted([{'pnl': 4}, {'option_price': 5}])
        with self.assertRaises(ValueError):
            request_stage(p, 'SELECTION', {})
        self.assertEqual(len(p.calls), 2)

    def test_provider_requires_client_and_model(self):
        with self.assertRaises(ValueError):
            OpenAiSimulationPort(None, 'test')
        with self.assertRaises(ValueError):
            OpenAiSimulationPort(object(), '')

    def test_invalid_stage_rejected_before_call(self):
        p = Scripted([])
        with self.assertRaises(ValueError):
            request_stage(p, 'PRICE', {})
        self.assertEqual(p.calls, [])

    def test_malformed_provider_response_gets_one_revision(self):
        class Malformed(Scripted):
            def complete_json(self, stage, payload):
                self.calls.append((stage, payload))
                item = next(self.responses)
                if item == 'malformed':
                    raise ValueError('provider returned malformed JSON')
                return item
        p = Malformed(['malformed', {'assumptions': {}}])
        self.assertEqual(request_stage(p, 'ASSUMPTIONS', {}), {'assumptions': {}})
        self.assertEqual(len(p.calls), 2)

    def test_wrong_stage_shape_gets_revision(self):
        p = Scripted([{'unexpected': {}}, {'candidates': []}])
        self.assertEqual(request_stage(p, 'CANDIDATES', {}), {'candidates': []})
        self.assertEqual(len(p.calls), 2)

    def test_openai_adapter_keeps_response_id_and_json_object(self):
        calls = []
        def create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(id='resp-123', choices=[SimpleNamespace(
                message=SimpleNamespace(content='{"candidates": []}'))])
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        port = OpenAiSimulationPort(client, 'test-model')
        self.assertEqual(port.complete_json('CANDIDATES', {'x': 1}), {'candidates': []})
        self.assertEqual(port.last_response_id, 'resp-123')
        self.assertEqual(calls[0]['response_format'], {'type': 'json_object'})

    def test_assumption_prompt_specifies_exact_flat_fields_and_bounds(self):
        calls = []
        def create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(id='resp-1', choices=[SimpleNamespace(
                message=SimpleNamespace(content='{"assumptions": {}}'))])
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        OpenAiSimulationPort(client, 'test-model').complete_json('ASSUMPTIONS', {})
        system = calls[0]['messages'][0]['content']
        self.assertIn('purchase_tonnes', system)
        self.assertIn('sale_pass_through', system)
        self.assertIn('no extra keys', system)

    def test_candidate_prompt_specifies_distinct_quote_ids_and_long_direction(self):
        calls = []
        def create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(id='resp-1', choices=[SimpleNamespace(
                message=SimpleNamespace(content='{"candidates": []}'))])
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        OpenAiSimulationPort(client, 'test-model').complete_json('CANDIDATES', {})
        system = calls[0]['messages'][0]['content']
        self.assertIn('direction', system)
        self.assertIn('premium_quote_id', system)
        self.assertIn('SYN_FUTURE_PRICE', system)

    def test_selection_prompt_requires_a_compared_eligible_peer(self):
        calls = []
        def create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(id='resp-1', choices=[SimpleNamespace(
                message=SimpleNamespace(content='{"candidate_id":"C1","input_hash":"h",'
                                                 '"scenario_set_hash":"s","cited_metrics":{},'
                                                 '"tradeoff":"test"}'))])
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        OpenAiSimulationPort(client, 'test-model').complete_json('SELECTION', {})
        system = calls[0]['messages'][0]['content']
        self.assertIn('at least one other eligible derivative', system)
