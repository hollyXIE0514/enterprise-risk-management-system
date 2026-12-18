"""Model-path mathematical limits with no observed market snapshots."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_model_paths import (
    price_local_vol_paths, price_two_factor_paths,
)
from app.derivative.pricing_path import price_lognormal_paths


class ModelPathTests(unittest.TestCase):
    def test_constant_local_volatility_reduces_to_flat_gbm(self):
        payoff = lambda path: max(path[-1] - 1, 0)
        flat = price_lognormal_paths(1, .03, .2, (0, .5, 1), .9,
                                     payoff, paths=40, seed=7)
        local = price_local_vol_paths(1, .03, lambda t, s: .2,
                                      (0, .5, 1), .9, payoff,
                                      paths=40, seed=7)
        self.assertEqual(local, flat)

    def test_zero_factor_volatility_reprices_supplied_forward_curve(self):
        result = price_two_factor_paths((1, 2, 3), (0, .5, 1), .8, 0, 0, 0,
                                        .9, lambda path: path[-1],
                                        paths=2, seed=3)
        self.assertAlmostEqual(result.value, 2.7)
        self.assertEqual(result.standard_error, 0)

    def test_two_factor_forward_is_preserved_in_expectation(self):
        result = price_two_factor_paths((1, 1.2), (0, 1), .5, .2, .1, .3,
                                        1, lambda path: path[-1],
                                        paths=4000, seed=9)
        self.assertLess(abs(result.value - 1.2), 4 * result.standard_error)

    def test_seed_and_invalid_correlation(self):
        args = ((1, 1), (0, 1), .3, .2, .1, 0, 1,
                lambda path: max(path[-1] - 1, 0))
        a = price_two_factor_paths(*args, paths=50, seed=11)
        b = price_two_factor_paths(*args, paths=50, seed=11)
        self.assertEqual(a, b)
        with self.assertRaises(ValueError):
            price_two_factor_paths((1, 1), (0, 1), .3, .2, .1, 1.1, 1,
                                   lambda path: path[-1], paths=2, seed=1)

    def test_extreme_reversion_does_not_erase_short_factor_variance(self):
        payoff = lambda path: max(path[-1] - 1, 0)
        fast = price_two_factor_paths((1, 1), (0, 1), 1e308, 1e154, 0, 0,
                                      1, payoff, paths=100, seed=1)
        slow = price_two_factor_paths((1, 1), (0, 1e-10), 1e-320, 1, 0, 0,
                                      1, payoff, paths=100, seed=1)
        self.assertGreater(fast.value, .05)
        self.assertGreater(slow.value, 1e-7)
