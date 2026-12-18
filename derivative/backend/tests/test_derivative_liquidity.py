"""Cash-balance identities; no market margin schedule or enterprise case."""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.liquidity import LiquidityEvent, calculate_liquidity_need


DAY_A = date(2030, 1, 2)
DAY_B = date(2030, 1, 3)


class LiquidityTests(unittest.TestCase):
    def test_refundable_margin_creates_peak_cash_need_not_permanent_loss(self):
        result = calculate_liquidity_need((
            LiquidityEvent("post", "rule", DAY_A, "UNIT", "MARGIN", -5),
            LiquidityEvent("return", "rule", DAY_B, "UNIT", "MARGIN", 5),
        ), initial_cash=2)
        self.assertEqual(result.peak_external_funding, 3)
        self.assertEqual(tuple(x.closing_balance for x in result.dated_balances),
                         (-3, 2))

    def test_same_date_receipt_offsets_outflow_at_date_granularity(self):
        result = calculate_liquidity_need((
            LiquidityEvent("receive", "rule", DAY_A, "UNIT", "OTHER", 2),
            LiquidityEvent("post", "rule", DAY_A, "UNIT", "COLLATERAL", -4),
        ), initial_cash=1)
        self.assertEqual(result.peak_external_funding, 1)

    def test_duplicate_id_mixed_currency_and_negative_start_rejected(self):
        one = LiquidityEvent("a", "rule", DAY_A, "UNIT", "MARGIN", -1)
        for events, start in (
            ((one, one), 0),
            ((one, LiquidityEvent("b", "rule", DAY_B, "OTHER", "MARGIN", 1)), 0),
            ((one,), -1),
        ):
            with self.subTest(events=events, start=start), self.assertRaises(ValueError):
                calculate_liquidity_need(events, start)


if __name__ == "__main__":
    unittest.main()
