import io
import unittest

from backend.tests.test_derivative_simulation_assumptions import FIXTURE
from backend.tests.test_derivative_simulation_runner import Port
from backend.app.derivative.simulation_runner import run_simulation
from backend.app.derivative.simulation_output import build_test_output
from backend.app.derivative.simulation_console import TerminalProgress, render_summary


class ConsoleTests(unittest.TestCase):
    def test_runner_emits_ordered_stages_without_secrets(self):
        events = []
        run = run_simulation(Port(), FIXTURE, progress=lambda stage, status, detail: events.append((stage, status, detail)))
        self.assertEqual(run.status, 'TEST_COMPLETE')
        self.assertEqual([stage for stage, status, _ in events if status == 'START'],
                         ['ASSUMPTIONS', 'EXPOSURE', 'CANDIDATES', 'PRICING', 'EVALUATION', 'SELECTION'])
        self.assertEqual(events[-1][:2], ('SELECTION', 'DONE'))
        self.assertNotIn('OPENAI_API_KEY', str(events))

    def test_chinese_progress_and_result_summary(self):
        stream = io.StringIO()
        console = TerminalProgress(stream)
        console.begin()
        console.update('ASSUMPTIONS', 'START', None)
        console.update('ASSUMPTIONS', 'DONE', None)
        result = build_test_output(run_simulation(Port(), FIXTURE))
        console.finish(result, '仿真数据/本轮.json')
        value = stream.getvalue()
        for text in ('Derivative 仿真', '企业假设', '进行中', '完成', '测试完成',
                     '美式看涨期权', '模型理论价', '权利金', '正式交接：停估', '仿真数据/本轮.json'):
            self.assertIn(text, value)
        self.assertNotIn('OPENAI_API_KEY', value)

    def test_suspended_summary_names_reason_without_claiming_success(self):
        result = build_test_output(run_simulation(Port(), FIXTURE))
        result['status'] = 'SUSPENDED'
        result['issues'] = ['no_eligible_candidate']
        summary = render_summary(result, '仿真数据/停估.json')
        self.assertIn('本轮停估', summary)
        self.assertIn('没有通过约束的候选合约', summary)
        self.assertNotIn('测试完成', summary)
        self.assertNotIn('最终选择：', summary)
