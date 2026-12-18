"""评测集测试。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import evaluation  # noqa: E402


class EvaluationTests(unittest.TestCase):
    def test_suite_passes(self):
        report = evaluation.run_suite()
        self.assertEqual(report["total"], 30)
        self.assertEqual(report["passed"], 30)
        self.assertEqual(report["rate"], 1.0)

    def test_tampered_expectation_fails(self):
        cases = [{
            "id": "X01", "tool": "get_relation", "args": {"id": "H-2026-031"},
            "expect": {"status": "terminated"},
        }]
        report = evaluation.run_suite(cases)
        self.assertEqual(report["passed"], 0)
        self.assertTrue(report["results"][0]["mismatches"])

    def test_bad_tool_reports_error(self):
        cases = [{"id": "X02", "tool": "not_a_tool", "args": {}, "expect": {}}]
        report = evaluation.run_suite(cases)
        self.assertFalse(report["results"][0]["passed"])
        self.assertIn("未知工具", report["results"][0]["error"])


if __name__ == "__main__":
    unittest.main()
