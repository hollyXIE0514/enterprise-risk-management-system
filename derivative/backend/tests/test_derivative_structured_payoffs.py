"""Hand-derived state-payoff identities without company or market records."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_structured_payoffs import (
    AccumulatorPayoff, CliquetPayoff, CorridorAccrualPayoff,
    DeaccumulatorPayoff,
)
from app.derivative.pricing_path import price_lognormal_paths


class StructuredPayoffTests(unittest.TestCase):
    def test_corridor_counts_only_explicit_observations_and_boundary_rule(self):
        inclusive = CorridorAccrualPayoff((1, 2, 3), 1, 2, 3, True, 1)
        exclusive = CorridorAccrualPayoff((1, 2, 3), 1, 2, 3, False, 1)
        path = (99, 1, 1.5, 2)
        self.assertEqual(inclusive(path), 12)
        self.assertEqual(exclusive(path), 6)

    def test_cliquet_caps_each_reset_before_global_cap(self):
        payoff = CliquetPayoff((0, 1, 2), 100, 1, 0, .1, 0, .15)
        self.assertAlmostEqual(payoff((100, 120, 90)), 10)
        self.assertAlmostEqual(payoff((100, 120, 144)), 15)

    def test_cliquet_extreme_ratio_does_not_hide_zero_participation(self):
        payoff = CliquetPayoff((0, 1), 1, 0, -1, 1, -1, 1)
        self.assertEqual(payoff((1e-300, 1e300)), 0)

    def test_cliquet_extreme_ratio_preserves_small_participation(self):
        payoff = CliquetPayoff((0, 1), 1, 1e-300, 0, 1e12, 0, 1e12)
        self.assertAlmostEqual(payoff((1e-210, 1e100)) / 1e10, 1, places=6)

    def test_accumulator_checks_knockout_before_that_fixing(self):
        payoff = AccumulatorPayoff((1, 2), 10, 1, 2, 15, True)
        self.assertEqual(payoff((10, 12, 15)), 2)
        self.assertEqual(payoff((10, 15, 12)), 0)

    def test_accumulator_leverages_loss_and_stops_on_capped_target(self):
        payoff = AccumulatorPayoff((1, 2, 3), 10, 1, 2, None, True,
                                   target_gain=3, prior_gain=1)
        self.assertEqual(payoff((10, 9, 14, 20)), 0)
        already_redeemed = AccumulatorPayoff((1, 2), 10, 1, 2, None, True,
                                             target_gain=3, prior_gain=3)
        self.assertEqual(already_redeemed((10, 0, 0)), 0)

    def test_degenerate_path_estimator_accepts_code_owned_rule(self):
        payoff = CorridorAccrualPayoff((1, 2), .5, 2, 3, True, 0)
        result = price_lognormal_paths(1, 0, 0, (0, .5, 1), .9,
                                       payoff, paths=2, seed=7)
        self.assertAlmostEqual(result.value, 5.4)
        self.assertEqual(result.standard_error, 0)

    def test_deaccumulator_leverages_high_price_loss_and_knocks_out_below(self):
        payoff = DeaccumulatorPayoff((1, 2), 10, 1, 2, 5, True)
        self.assertEqual(payoff((10, 12, 5)), -4)
        self.assertEqual(payoff((10, 5, 12)), 0)

    def test_missing_event_conventions_are_rejected(self):
        with self.assertRaises(ValueError):
            AccumulatorPayoff((1, 1), 10, 1, 2, None, True)((10, 11))
        with self.assertRaises(ValueError):
            CorridorAccrualPayoff((1,), 2, 1, 1, True, 0)((1, 1))
