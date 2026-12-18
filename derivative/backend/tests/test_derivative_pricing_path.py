"""Dimensionless payoff vectors and mathematical Monte Carlo checks only."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_path import (
    BarrierPayoff,
    DigitalPayoff,
    FixedAsianPayoff,
    FixedLookbackPayoff,
    FloatingAsianPayoff,
    FloatingLookbackPayoff,
    ForwardStartPayoff,
    price_lognormal_paths,
    price_normal_paths,
)


class PathOptionPricingTests(unittest.TestCase):
    def test_fixed_and_floating_asian_use_only_declared_fixings(self):
        path = (1, 2, 3)
        self.assertEqual(FixedAsianPayoff("CALL", 1, (0, 1))(path), 0.5)
        self.assertEqual(FloatingAsianPayoff("CALL", (0, 1))(path), 1.5)

    def test_barrier_equal_touch_obeys_inclusion_and_observation_grid(self):
        path = (1, 2, 1.5)
        inclusive = BarrierPayoff("CALL", 1, "UP_OUT", 2, (1,), True, 0.1)
        exclusive = BarrierPayoff("CALL", 1, "UP_OUT", 2, (1,), False, 0.1)
        unobserved = BarrierPayoff("CALL", 1, "UP_OUT", 2, (0, 2), True, 0.1)
        self.assertEqual(inclusive(path), 0.1)
        self.assertEqual(exclusive(path), 0.5)
        self.assertEqual(unobserved(path), 0.5)

    def test_fixed_and_floating_lookback_respect_declared_observations(self):
        path = (1, 2, 1.5)
        self.assertEqual(FixedLookbackPayoff("CALL", 1, (0, 1, 2))(path), 1)
        self.assertEqual(FloatingLookbackPayoff("PUT", (0, 1, 2))(path), 0.5)

    def test_forward_start_strike_is_set_at_declared_index(self):
        self.assertAlmostEqual(ForwardStartPayoff("CALL", 1, 1)((1, 1.2, 1.5)),
                               0.3)

    def test_digital_equality_is_explicit(self):
        path = (1, 2)
        self.assertEqual(DigitalPayoff("CALL", 2, 5, True)(path), 5)
        self.assertEqual(DigitalPayoff("CALL", 2, 5, False)(path), 0)

    def test_zero_volatility_path_price_has_zero_sampling_error(self):
        result = price_lognormal_paths(
            1, 0, 0, (0, 0.5, 1), math.exp(-0.1),
            FixedAsianPayoff("CALL", 0.5, (1, 2)),
            paths=8, seed=7,
        )
        self.assertEqual(result.value, 0.5 * math.exp(-0.1))
        self.assertEqual(result.standard_error, 0)

    def test_seed_reproduces_nonzero_volatility_estimate(self):
        args = (1, 0, 0.2, (0, 0.5, 1), 1,
                FixedAsianPayoff("CALL", 1, (1, 2)))
        first = price_lognormal_paths(*args, paths=1000, seed=11)
        second = price_lognormal_paths(*args, paths=1000, seed=11)
        self.assertEqual(first, second)
        self.assertGreater(first.standard_error, 0)

    def test_normal_path_engine_accepts_negative_underlying(self):
        result = price_normal_paths(
            -1, 0, 0, (0, 1), 1,
            FixedAsianPayoff("CALL", -2, (1,)), paths=8, seed=3,
        )
        self.assertEqual(result.value, 1)
        self.assertEqual(result.standard_error, 0)

    def test_large_finite_payoffs_keep_finite_sampling_error(self):
        result = price_lognormal_paths(
            1, 0, 1, (0, 1), 1,
            DigitalPayoff("CALL", 1, 1e155, False), paths=2, seed=0,
        )
        self.assertTrue(math.isfinite(result.value))
        self.assertTrue(math.isfinite(result.standard_error))
        self.assertGreater(result.standard_error, 0)

    def test_invalid_observation_or_monitoring_cannot_be_priced(self):
        with self.assertRaises(ValueError):
            FixedAsianPayoff("CALL", 1, (3,))((1, 2))
        with self.assertRaises(ValueError):
            BarrierPayoff("CALL", 1, "UP_OUT", 2, (1,), True, 0,
                          monitoring="CONTINUOUS")((1, 2))
        with self.assertRaises(ValueError):
            price_lognormal_paths(1, 0, 0.2, (0, 1, 0.5), 1,
                                  FixedAsianPayoff("CALL", 1, (1,)),
                                  paths=8, seed=1)
        with self.assertRaises(ValueError):
            price_lognormal_paths(1, 0, 0.2, (0, 10 ** 1000), 1,
                                  FixedAsianPayoff("CALL", 1, (1,)),
                                  paths=8, seed=1)


if __name__ == "__main__":
    unittest.main()
