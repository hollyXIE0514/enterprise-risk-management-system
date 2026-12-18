"""First passage mathematical limits; no observed market inputs."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_continuous_touch_rebate import (
    price_continuous_first_touch_rebate,
)


class ContinuousTouchRebateTests(unittest.TestCase):
    def test_zero_rate_driftless_hit_probability(self):
        level = price_continuous_first_touch_rebate(
            initial_level=1, barrier=2, direction="UP", volatility=1,
            drift_rate=0.5, maturity=1, discount_rate=0,
            rebate=1, prior_hit=False, inclusive=True, steps=4096)
        expected = math.erfc(math.log(2) / math.sqrt(2))
        self.assertAlmostEqual(level, expected, places=5)

    def test_deterministic_hit_time_and_prior_hit(self):
        shared = dict(initial_level=1, barrier=2, direction="UP",
                      volatility=0, drift_rate=math.log(2), maturity=2,
                      discount_rate=0.1, rebate=3, inclusive=True,
                      steps=64)
        self.assertAlmostEqual(price_continuous_first_touch_rebate(
            prior_hit=False, **shared), 3 * math.exp(-0.1))
        self.assertEqual(price_continuous_first_touch_rebate(
            prior_hit=True, **shared), 0)

    def test_invalid_barrier_and_steps_rejected(self):
        shared = dict(initial_level=1, barrier=0, direction="UP",
                      volatility=0.2, drift_rate=0, maturity=1,
                      discount_rate=0, rebate=1, prior_hit=False,
                      inclusive=True, steps=4)
        with self.assertRaises(ValueError):
            price_continuous_first_touch_rebate(**shared)
        shared["barrier"] = 2
        shared["steps"] = 3
        with self.assertRaises(ValueError):
            price_continuous_first_touch_rebate(**shared)


if __name__ == "__main__":
    unittest.main()
