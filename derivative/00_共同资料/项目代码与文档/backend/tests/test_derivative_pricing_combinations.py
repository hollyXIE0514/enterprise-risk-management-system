"""Explicit economic-leg aggregation, without inferred company terms."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_combinations import PricedLeg, combine_leg_prices


class CombinationPricingTests(unittest.TestCase):
    def test_signed_leg_values_reconcile_exactly(self):
        legs = (
            PricedLeg("CALL", "LONG", 1, 1, 0.4),
            PricedLeg("PUT", "SHORT", 2, 1, 0.1),
        )
        self.assertAlmostEqual(combine_leg_prices(legs), 0.2, places=14)

    def test_quantity_and_multiplier_both_change_total(self):
        legs = (PricedLeg("CALL", "LONG", 2, 3, 0.5),)
        self.assertEqual(combine_leg_prices(legs), 3)

    def test_missing_or_invalid_leg_cannot_be_priced(self):
        with self.assertRaises(ValueError):
            combine_leg_prices(())
        with self.assertRaises(ValueError):
            combine_leg_prices((PricedLeg("CALL", "SHORT", -1, 1, 0.2),))


if __name__ == "__main__":
    unittest.main()
