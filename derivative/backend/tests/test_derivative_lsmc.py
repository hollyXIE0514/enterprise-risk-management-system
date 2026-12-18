"""Least-squares exercise identities without observed market cases."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_lsmc import price_bermudan_lsmc
from app.derivative.pricing_path import price_lognormal_paths
from app.derivative.pricing_tree import price_binomial_option


class LsmcTests(unittest.TestCase):
    def test_zero_volatility_exercise_is_deterministic(self):
        value = price_bermudan_lsmc(110, 100, 0, 0, 0,
                                    (0, .5, 1), (1, 2), "CALL",
                                    paths=100, seed=4)
        self.assertEqual(value.value, 10)
        self.assertEqual(value.standard_error, 0)

    def test_expiry_only_matches_plain_path_estimator(self):
        result = price_bermudan_lsmc(1, 1, .03, 0, .2,
                                     (0, .5, 1), (2,), "CALL",
                                     paths=100, seed=5)
        plain = price_lognormal_paths(1, .03, .2, (0, .5, 1),
                                      math.exp(-.03),
                                      lambda p: max(p[-1] - 1, 0),
                                      paths=100, seed=5)
        self.assertEqual(result, plain)

    def test_bermudan_put_is_near_independent_tree(self):
        result = price_bermudan_lsmc(100, 100, .05, 0, .2,
                                     (0, .25, .5, .75, 1), (1, 2, 3, 4),
                                     "PUT", paths=2000, seed=7)
        tree = price_binomial_option(100, 100, .05, .05, .2, 1,
                                     "PUT", "BERMUDAN", steps=200,
                                     exercise_steps=(50, 100, 150, 200))
        self.assertAlmostEqual(result.value, tree, delta=.6)
        self.assertGreater(result.standard_error, 0)
        self.assertEqual(result,
                         price_bermudan_lsmc(100, 100, .05, 0, .2,
                                              (0, .25, .5, .75, 1),
                                              (1, 2, 3, 4), "PUT",
                                              paths=2000, seed=7))

    def test_invalid_exercise_schedule_rejected(self):
        with self.assertRaises(ValueError):
            price_bermudan_lsmc(1, 1, 0, 0, .2, (0, 1), (0,),
                                 "CALL", paths=100, seed=1)

    def test_time_zero_policy_is_frozen_from_training_sample(self):
        result = price_bermudan_lsmc(90, 100, .05, 0, .2, (0, 1),
                                     (0, 1), "PUT", paths=10, seed=2)
        self.assertLess(result.value, 9)
        self.assertGreater(result.standard_error, 0)

    def test_deterministic_branch_rejects_nonfinite_level(self):
        with self.assertRaises(ValueError):
            price_bermudan_lsmc(1e308, 1, 0, -1, 0, (0, 1),
                                 (0, 1), "CALL", paths=10, seed=1)
