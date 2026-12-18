import runpy
import io
import json
import unittest
from pathlib import Path
from unittest.mock import Mock
from backend.tests.test_derivative_simulation_assumptions import FIXTURE
from backend.tests.test_derivative_simulation_runner import Port
from backend.app.derivative.simulation_console import TerminalProgress


CLI = runpy.run_path(str(Path(__file__).resolve().parents[2] / '仿真数据' / 'run_llm_simulation.py'), run_name='test_import')


class CliFailureReasonTests(unittest.TestCase):
    def test_reports_known_stage_without_echoing_unknown_error(self):
        safe = CLI['safe_failure_reason']
        self.assertEqual(safe(ValueError('candidate proposal failed after one revision')),
                         'candidate proposal failed after one revision')
        self.assertEqual(safe(ValueError('sk-secret-value')), 'ValueError')

    def test_cli_execution_prints_chinese_progress_and_writes_json(self):
        class Sink:
            content = None
            def write_text(self, content, encoding):
                self.content = content
            def __str__(self):
                return '仿真数据/测试输出.json'
        sink, stream = Sink(), io.StringIO()
        code = CLI['execute_simulation'](Port(), FIXTURE, sink, TerminalProgress(stream))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(sink.content)['status'], 'TEST_COMPLETE')
        self.assertIn('[进行中] 生成并冻结企业假设', stream.getvalue())
        self.assertIn('完整 JSON：仿真数据/测试输出.json', stream.getvalue())

    def test_redirected_console_uses_utf8_for_chinese_output(self):
        stream = Mock()
        stream.isatty.return_value = False
        CLI['prepare_console_encoding'](stream)
        stream.reconfigure.assert_called_once_with(encoding='utf-8')

    def test_output_write_failure_is_not_called_provider_failure(self):
        class BadSink:
            def write_text(self, content, encoding):
                raise OSError('disk unavailable')
        stream = io.StringIO()
        code = CLI['execute_simulation'](Port(), FIXTURE, BadSink(), TerminalProgress(stream))
        self.assertEqual(code, 1)
        self.assertIn('保存测试结果', stream.getvalue())
        self.assertIn('文件写入失败', stream.getvalue())
