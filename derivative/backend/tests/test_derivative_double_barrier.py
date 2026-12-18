"""Two-sided Brownian bridge identities, not observed market cases."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_double_barrier import (
    double_bridge_survival_probability,
    price_continuous_double_barrier,
)
from app.derivative.pricing_path import price_lognormal_paths


class DoubleBarrierTests(unittest.TestCase):
    def test_symmetric_bridge_matches_two_sided_reflection_series(self):
        survival = double_bridge_survival_probability(
            1, 1, math.exp(-1), math.e, 1, 1)
        expected = 1 - 2 * math.exp(-2) + 2 * math.exp(-8)
        self.assertAlmostEqual(survival, expected, places=6)

    def test_touch_and_zero_volatility_have_exact_limits(self):
        self.assertEqual(double_bridge_survival_probability(1, 2, .5, 2, 1, 1), 0)
        self.assertEqual(double_bridge_survival_probability(1, 1, .5, 2, 0, 1), 1)
        self.assertEqual(double_bridge_survival_probability(1, 3, .5, 2, 0, 1), 0)

    def test_in_out_parity_and_prior_hit(self):
        args = dict(initial_level=1, strike=1, lower=.5, upper=2, right="CALL",
                    volatility=.2, drift_rate=0, time_grid=(0, .5, 1),
                    discount_factor=.9, rebate_at_expiry=0, paths=200, seed=7)
        out = price_continuous_double_barrier(**args, knock="OUT", prior_hit=False)
        in_ = price_continuous_double_barrier(**args, knock="IN", prior_hit=False)
        vanilla = price_lognormal_paths(1, 0, .2, (0, .5, 1), .9,
                                       lambda p: max(p[-1] - 1, 0),
                                       paths=200, seed=7)
        self.assertAlmostEqual(out.value + in_.value, vanilla.value, places=12)
        hit_out = price_continuous_double_barrier(**args, knock="OUT", prior_hit=True)
        hit_in = price_continuous_double_barrier(**args, knock="IN", prior_hit=True)
        self.assertEqual(hit_out.value, 0)
        self.assertAlmostEqual(hit_in.value, vanilla.value, places=12)

    def test_crossed_levels_are_rejected(self):
        with self.assertRaises(ValueError):
            double_bridge_survival_probability(1, 1, 2, .5, .2, 1)

    def test_tiny_variance_with_distant_endpoints_avoids_underflow(self):
        survival = double_bridge_survival_probability(1.1, 1.9, 1, 2, 1e-6, 1)
        self.assertAlmostEqual(survival, 1)
