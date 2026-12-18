"""Dimensionless multi-underlying identities; no observed market records."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_multi import (
    BasketPayoff,
    BestWorstPayoff,
    SpreadPayoff,
    price_correlated_lognormal_paths,
)


class MultiUnderlyingPricingTests(unittest.TestCase):
    def test_basket_spread_and_best_of_payoffs_are_explicit(self):
        paths = ((1, 2), (2, 3))
        self.assertEqual(BasketPayoff((0.5, 0.5), 2, "CALL", 1)(paths), 0.5)
        self.assertEqual(SpreadPayoff(1, 0, 0, "CALL", 1)(paths), 1)
        self.assertEqual(BestWorstPayoff("BEST", 2, "CALL", 1)(paths), 1)
        self.assertEqual(BestWorstPayoff("WORST", 2, "CALL", 1)(paths), 0)

    def test_zero_volatility_multi_price_is_exact(self):
        result = price_correlated_lognormal_paths(
            (1, 2), (0, 0), (0, 0), ((1, 0), (0, 1)),
            (0, 1), 1, SpreadPayoff(1, 0, 0, "CALL", 1),
            paths=8, seed=3,
        )
        self.assertEqual(result.value, 1)
        self.assertEqual(result.standard_error, 0)

    def test_nonpositive_semidefinite_correlation_is_rejected(self):
        with self.assertRaises(ValueError):
            price_correlated_lognormal_paths(
                (1, 1, 1), (0, 0, 0), (0.2, 0.2, 0.2),
                ((1, 0.9, 0.9), (0.9, 1, -0.9), (0.9, -0.9, 1)),
                (0, 1), 1, BasketPayoff((1, 1, 1), 1, "CALL", 1),
                paths=8, seed=3,
            )

    def test_seed_reproduces_correlated_estimate(self):
        args = ((1, 1), (0, 0), (0.2, 0.3), ((1, 0.4), (0.4, 1)),
                (0, 1), 1, BasketPayoff((0.5, 0.5), 1, "CALL", 1))
        first = price_correlated_lognormal_paths(*args, paths=1000, seed=4)
        second = price_correlated_lognormal_paths(*args, paths=1000, seed=4)
        self.assertEqual(first, second)
        self.assertGreater(first.standard_error, 0)


if __name__ == "__main__":
    unittest.main()
