"""上游估值模型提取与中文标签测试。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import valuation_models  # noqa: E402


class ValuationModelsTests(unittest.TestCase):
    def test_extracts_component_models_once(self):
        terms = {"components": [
            {"model": "BLACK76"}, {"model": "BLACK76"},
        ]}
        self.assertEqual(valuation_models.from_terms(terms), "BLACK76")
        self.assertEqual(valuation_models.label("BLACK76"), "Black-76")

    def test_missing_model_is_explicit(self):
        self.assertEqual(valuation_models.from_terms({"components": [{"strike": 1}]}), "")
        self.assertEqual(valuation_models.label(""), "上游未提供")

    def test_unknown_code_remains_visible(self):
        self.assertEqual(valuation_models.label("CUSTOM_MODEL"), "CUSTOM_MODEL")


if __name__ == "__main__":
    unittest.main()
