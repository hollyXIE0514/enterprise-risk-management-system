import os
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.app.derivative.llm_config import load_llm_config, _read_dotenv


class FakeEnvPath:
    def __init__(self, content):
        self.content = content
    def exists(self):
        return True
    def is_file(self):
        return True
    def read_text(self, encoding):
        return self.content


class LlmConfigTests(unittest.TestCase):
    def test_reads_project_root_dotenv_without_mutating_process_environment(self):
        content = '# local config\nDERIVATIVE_MODEL="example-model"\nOPENAI_API_KEY="test-secret"\nOPENAI_BASE_URL=https://example.invalid/v1\n'
        with patch('backend.app.derivative.llm_config._read_dotenv', return_value=_read_dotenv(FakeEnvPath(content))):
            before = os.environ.get('OPENAI_API_KEY')
            config = load_llm_config(Path.cwd(), environ={})
            self.assertEqual((config.model, config.api_key, config.base_url),
                             ('example-model', 'test-secret', 'https://example.invalid/v1'))
            self.assertEqual(os.environ.get('OPENAI_API_KEY'), before)
            self.assertNotIn('test-secret', repr(config))

    def test_environment_overrides_file_and_legacy_model_name_works(self):
        local = _read_dotenv(FakeEnvPath('DERIVATIVE_SIM_MODEL=old\nOPENAI_API_KEY=file-key\n'))
        with patch('backend.app.derivative.llm_config._read_dotenv', return_value=local):
            config = load_llm_config(Path.cwd(), environ={'DERIVATIVE_MODEL': 'new', 'OPENAI_API_KEY': 'env-key'})
            self.assertEqual((config.model, config.api_key), ('new', 'env-key'))
            self.assertEqual(load_llm_config(Path.cwd(), environ={}).model, 'old')

    def test_missing_or_placeholder_values_fail_without_secret_in_error(self):
        local = _read_dotenv(FakeEnvPath('DERIVATIVE_MODEL=<configured-model>\nOPENAI_API_KEY=secret\n'))
        with patch('backend.app.derivative.llm_config._read_dotenv', return_value=local):
            with self.assertRaisesRegex(ValueError, 'DERIVATIVE_MODEL') as ctx:
                load_llm_config(Path.cwd(), environ={})
            self.assertNotIn('secret', str(ctx.exception))

    def test_no_code_execution_or_variable_expansion(self):
        local = _read_dotenv(FakeEnvPath('DERIVATIVE_MODEL=good\nOPENAI_API_KEY=${OTHER}\n'))
        with patch('backend.app.derivative.llm_config._read_dotenv', return_value=local):
            with self.assertRaises(ValueError):
                load_llm_config(Path.cwd(), environ={})

    def test_example_placeholders_are_not_usable_credentials(self):
        local = _read_dotenv(FakeEnvPath('DERIVATIVE_MODEL=your-model-id\nOPENAI_API_KEY=your-api-key\n'))
        with patch('backend.app.derivative.llm_config._read_dotenv', return_value=local):
            with self.assertRaises(ValueError):
                load_llm_config(Path.cwd(), environ={})
