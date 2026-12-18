"""Spot-GBM finite-difference convergence identities, not market cases."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_analytic import price_spot_gbm
from app.derivative.pricing_finite_difference import price_spot_fd


class FiniteDifferenceTests(unittest.TestCase):
    def test_european_call_agrees_with_spot_analytic_formula(self):
        value = price_spot_fd(100, 100, .05, 0, .2, 1, "CALL", "EUROPEAN",
                              price_steps=200, time_steps=500, log_width=2)
        exact = price_spot_gbm(100, 100, .05, 0, .2, 1, "CALL")
        self.assertAlmostEqual(value, exact, delta=.06)

    def test_american_put_is_not_below_same_grid_european(self):
        args = (100, 100, .05, 0, .2, 1, "PUT")
        euro = price_spot_fd(*args, "EUROPEAN", price_steps=200,
                              time_steps=500, log_width=2)
        american = price_spot_fd(*args, "AMERICAN", price_steps=200,
                                  time_steps=500, log_width=2)
        self.assertGreaterEqual(american, euro)
        self.assertLessEqual(american, 100)

    def test_unstable_grid_rejected_and_zero_volatility_limit(self):
        with self.assertRaises(ValueError):
            price_spot_fd(100, 100, .05, 0, .2, 1, "CALL", "EUROPEAN",
                          price_steps=200, time_steps=1, log_width=2)
        zero = price_spot_fd(110, 100, 0, 0, 0, 1, "CALL", "AMERICAN",
                             price_steps=20, time_steps=10, log_width=2)
        self.assertEqual(zero, 10)
