"""Brownian-bridge identities, not synthetic market observations."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_continuous_barrier import (
    bridge_survival_moving_probability,
    bridge_survival_probability,
    price_continuous_moving_barrier,
    price_continuous_single_barrier,
)
from app.derivative.pricing_path import BarrierPayoff, FixedLookbackPayoff, price_lognormal_paths


class ContinuousBarrierTests(unittest.TestCase):
    def test_upper_bridge_survival_matches_reflection_principle(self):
        expected = -math.expm1(-2 * math.log(2) ** 2)
        self.assertAlmostEqual(
            bridge_survival_probability(1, 1, 2, "UP", 1, 1, True),
            expected, places=14,
        )

    def test_zero_volatility_no_hit_has_exact_knockout_payoff(self):
        result = price_continuous_single_barrier(
            initial_level=1, strike=0.5, barrier=2, direction="UP",
            knock="OUT", right="CALL", volatility=0, drift_rate=0,
            time_grid=(0, 0.5, 1), discount_factor=0.9,
            rebate_at_expiry=0.1, prior_hit=False, inclusive=True,
            paths=8, seed=3,
        )
        self.assertEqual(result.value, 0.45)
        self.assertEqual(result.standard_error, 0)

    def test_prior_hit_knockout_pays_only_expiry_rebate(self):
        result = price_continuous_single_barrier(
            initial_level=1, strike=0.5, barrier=2, direction="UP",
            knock="OUT", right="CALL", volatility=0.2, drift_rate=0,
            time_grid=(0, 1), discount_factor=1,
            rebate_at_expiry=0.1, prior_hit=True, inclusive=True,
            paths=8, seed=3,
        )
        self.assertEqual(result.value, 0.1)
        self.assertEqual(result.standard_error, 0)

    def test_knock_in_plus_knock_out_equals_vanilla_without_rebate(self):
        shared = dict(initial_level=1, strike=1, barrier=1.5,
                      direction="UP", right="CALL", volatility=0.2,
                      drift_rate=0, time_grid=(0, 0.5, 1),
                      discount_factor=0.9, rebate_at_expiry=0,
                      prior_hit=False, inclusive=True, paths=1000, seed=11)
        outside = price_continuous_single_barrier(knock="OUT", **shared)
        inside = price_continuous_single_barrier(knock="IN", **shared)
        vanilla = price_lognormal_paths(
            1, 0, 0.2, (0, 0.5, 1), 0.9,
            FixedLookbackPayoff("CALL", 1, (2,)), paths=1000, seed=11,
        )
        self.assertAlmostEqual(outside.value + inside.value,
                               vanilla.value, places=13)

    def test_continuous_knockout_is_no_more_than_discrete_on_same_grid(self):
        continuous = price_continuous_single_barrier(
            initial_level=1, strike=1, barrier=1.5, direction="UP",
            knock="OUT", right="CALL", volatility=0.3, drift_rate=0,
            time_grid=(0, 1), discount_factor=1, rebate_at_expiry=0,
            prior_hit=False, inclusive=True, paths=1000, seed=17,
        )
        discrete = price_lognormal_paths(
            1, 0, 0.3, (0, 1), 1,
            BarrierPayoff("CALL", 1, "UP_OUT", 1.5, (0, 1), True, 0),
            paths=1000, seed=17,
        )
        self.assertLessEqual(continuous.value, discrete.value)

    def test_nonpositive_barrier_or_wrong_direction_is_rejected(self):
        with self.assertRaises(ValueError):
            bridge_survival_probability(1, 1, 0, "UP", 0.2, 1, True)
        with self.assertRaises(ValueError):
            bridge_survival_probability(1, 1, 2, "SIDE", 0.2, 1, True)

    def test_tiny_positive_volatility_has_stable_survival(self):
        self.assertEqual(
            bridge_survival_probability(1, 1, 2, "UP", 1e-200, 1, True),
            1,
        )

    def test_log_linear_moving_barrier_bridge_identity(self):
        expected = -math.expm1(-2 * math.log(2) * math.log(3))
        self.assertAlmostEqual(
            bridge_survival_moving_probability(
                1, 1, 2, 3, "UP", 1, 1, True), expected, places=14)
        self.assertEqual(bridge_survival_moving_probability(
            1, 1, 2, 0.5, "UP", 0, 1, True), 0)

    def test_flat_moving_barrier_matches_fixed_and_bad_curve_fails(self):
        shared = dict(initial_level=1, strike=1, direction="UP",
                      knock="OUT", right="CALL", volatility=0.2,
                      drift_rate=0, time_grid=(0, 0.5, 1),
                      discount_factor=0.9, rebate_at_expiry=0,
                      prior_hit=False, inclusive=True, paths=100, seed=2)
        fixed = price_continuous_single_barrier(barrier=1.5, **shared)
        moving = price_continuous_moving_barrier(
            barrier_levels=(1.5, 1.5, 1.5), **shared)
        self.assertEqual(moving, fixed)
        with self.assertRaises(ValueError):
            price_continuous_moving_barrier(barrier_levels=(1.5, 1.5), **shared)


if __name__ == "__main__":
    unittest.main()
