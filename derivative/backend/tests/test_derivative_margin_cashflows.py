"""Collateral-balance algebra, not an exchange margin schedule."""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.margin_cashflows import (
    CollateralRequirement,
    collateral_liquidity_need,
    schedule_collateral_movements,
)


A, B, C = date(2030, 1, 1), date(2030, 1, 2), date(2030, 1, 3)


class MarginCashflowTests(unittest.TestCase):
    def test_top_up_and_full_return_are_cash_not_pnl(self):
        requirements = (
            CollateralRequirement("a", "rule", A, 5),
            CollateralRequirement("b", "rule", B, 7),
            CollateralRequirement("c", "rule", C, 0),
        )
        movements = schedule_collateral_movements(requirements, "UNIT")
        self.assertEqual(tuple(x.amount for x in movements), (-5, -2, 7))
        self.assertEqual(tuple(x.kind for x in movements),
                         ("COLLATERAL",) * 3)
        self.assertEqual(collateral_liquidity_need(
            requirements, "UNIT", initial_cash=2).peak_external_funding, 5)

    def test_zero_opening_requirement_is_explicit_zero_movement(self):
        movements = schedule_collateral_movements((
            CollateralRequirement("a", "rule", A, 0),), "UNIT")
        self.assertEqual(movements[0].amount, 0)

    def test_same_date_and_negative_requirement_rejected(self):
        first = CollateralRequirement("a", "rule", A, 1)
        with self.assertRaises(ValueError):
            schedule_collateral_movements((first,
                CollateralRequirement("b", "rule", A, 2)), "UNIT")
        with self.assertRaises(ValueError):
            schedule_collateral_movements((
                CollateralRequirement("a", "rule", A, -1),), "UNIT")


if __name__ == "__main__":
    unittest.main()
