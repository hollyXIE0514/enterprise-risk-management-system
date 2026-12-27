"""结构化期权合约条款的文字汇总测试。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server.instrument_terms import price_summary  # noqa: E402


class InstrumentTermsTests(unittest.TestCase):
    def test_explicit_price_is_used_first(self):
        self.assertEqual(price_summary({"price": "7.0850", "components": [{"strike_cny_per_tonne": 1}]}), "7.0850")

    def test_barrier_option_summary_contains_strike_barrier_and_premium(self):
        text = price_summary({"components": [{
            "side": "LONG", "right": "PUT", "quantity_tonnes": 50,
            "strike_cny_per_tonne": 161740, "barrier_type": "DOWN_IN",
            "barrier_cny_per_tonne": 149740, "premium_per_tonne": 4742.783750135594,
            "exercise_style": "EUROPEAN",
        }]})
        self.assertIn("161,740", text)
        self.assertIn("向下敲入障碍价 149,740", text)
        self.assertIn("4,742.78", text)
        self.assertIn("237,139.19", text)
        self.assertIn("欧式", text)

    def test_no_terms_returns_blank(self):
        self.assertEqual(price_summary({}), "")


if __name__ == "__main__":
    unittest.main()
