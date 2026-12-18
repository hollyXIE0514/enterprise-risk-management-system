"""Aligned P&L and signed-quantity identities only."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.hedge_effectiveness import (
    ExposureQuantity,
    HedgeScenario,
    compare_hedge_effect,
    residual_quantities,
)


class HedgeEffectTests(unittest.TestCase):
    def test_extreme_loss_reduction_and_favourable_upside_surrender(self):
        rows = (HedgeScenario("s1", "UNIT", -10, -3),
                HedgeScenario("s2", "UNIT", 5, 2))
        result = compare_hedge_effect(rows, ("s1", "s2"),
                                      ("s1",), ("s2",))
        self.assertEqual(result.worst_unhedged_loss, 10)
        self.assertEqual(result.worst_hedged_loss, 3)
        self.assertEqual(result.worst_loss_reduction, 7)
        self.assertEqual(result.favourable_average_surrendered, 3)

    def test_residual_quantity_in_bucket(self):
        result = residual_quantities((
            ExposureQuantity("month-1", "UNIT", 10, -2, -5),
        ))
        self.assertEqual(result[0].residual_quantity, 3)

    def test_missing_scenario_and_duplicate_bucket_rejected(self):
        one = HedgeScenario("s1", "UNIT", -1, 0)
        with self.assertRaises(ValueError):
            compare_hedge_effect((one,), ("s1", "s2"), ("s1",), ("s2",))
        bucket = ExposureQuantity("same", "UNIT", 1, 0, -1)
        with self.assertRaises(ValueError):
            residual_quantities((bucket, bucket))


if __name__ == "__main__":
    unittest.main()
