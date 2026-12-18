import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

from run_derivative import run_menu


class RunMenuTests(unittest.TestCase):
    def _run(self, answers, returncode=0, details=None):
        prompts, lines, calls = [], [], []
        answers = iter(answers)
        def ask(prompt):
            prompts.append(prompt)
            return next(answers)
        def launch(command, *, cwd, check):
            calls.append((command, cwd, check))
            return SimpleNamespace(returncode=returncode)
        result = run_menu(ask=ask, say=lines.append, launch=launch,
                          root=Path.cwd(), run_id=lambda: '20261129_120000_abcdef01', details=details)
        return result, prompts, lines, calls

    def test_real_data_disabled_then_simulation_starts_immediately(self):
        code, prompts, lines, calls = self._run(['2', '1'])
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)
        command, cwd, check = calls[0]
        self.assertEqual(command[:2], [sys.executable, '-B'])
        self.assertEqual(Path(command[2]).name, 'run_multibatch_example.py')
        self.assertEqual(command[3], '--output-dir')
        self.assertIn('--riskcase', command)
        self.assertEqual(cwd, Path.cwd())
        self.assertFalse(check)
        output = '\n'.join(lines + prompts)
        self.assertIn('真实数据尚未接通', output)
        self.assertNotIn('确认', output)
        self.assertNotIn('OPENAI_API_KEY', output)

    def test_only_riskcase_simulation_is_shown_and_launches_with_details(self):
        code, _, lines, calls = self._run(['1'], details='all')
        self.assertEqual(code, 0)
        command, _, _ = calls[0]
        self.assertEqual(Path(command[2]).name, 'run_multibatch_example.py')
        self.assertEqual(Path(command[4]).parent.name, 'runtime')
        self.assertEqual(Path(command[4]).name, 'RiskCase混合仿真_20261129_120000_abcdef01')
        self.assertIn('--riskcase', command)
        self.assertEqual(command[command.index('--details') + 1], 'all')
        self.assertEqual([line for line in lines if '. ' in line and '仿真' in line],
                         ['1. RiskCase 行情混合仿真（v2.3）'])

    def test_removed_menu_numbers_do_not_launch_a_simulation(self):
        code, _, lines, calls = self._run(['3', '4', '0'])
        self.assertEqual(code, 0)
        self.assertEqual(calls, [])
        self.assertEqual('\n'.join(lines).count('请输入'), 2)

    def test_invalid_choice_and_exit_do_not_call_model(self):
        code, _, lines, calls = self._run(['x', '0'])
        self.assertEqual(code, 0)
        self.assertEqual(calls, [])
        self.assertIn('请输入', '\n'.join(lines))

    def test_child_failure_is_reported_without_claiming_success(self):
        code, _, lines, calls = self._run(['1'], returncode=1)
        self.assertEqual(code, 1)
        self.assertEqual(len(calls), 1)
        self.assertIn('本轮未完成', '\n'.join(lines))
