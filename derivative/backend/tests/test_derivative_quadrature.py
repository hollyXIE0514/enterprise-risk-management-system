"""Gaussian quadrature identities, not market input."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_analytic import price_bachelier, price_black76
from app.derivative.pricing_quadrature import (
    price_lognormal_quadrature, price_normal_quadrature,
)


class QuadratureTests(unittest.TestCase):
    def test_constant_payoff_integrates_normal_density(self):
        value = price_normal_quadrature(0, 1, 1, .9, lambda level: 1,
                                        grid_intervals=1000, z_limit=8)
        self.assertAlmostEqual(value, .9, places=8)

    def test_lognormal_call_agrees_with_black76(self):
        value = price_lognormal_quadrature(
            100, .2, 1, .95, lambda level: max(level - 100, 0),
            grid_intervals=4000, z_limit=8)
        exact = price_black76(100, 100, .2, 1, .95, "CALL")
        self.assertAlmostEqual(value, exact, delta=.001)

    def test_normal_put_allows_negative_forward(self):
        value = price_normal_quadrature(
            -2, 3, 1, .9, lambda level: max(1 - level, 0),
            grid_intervals=4000, z_limit=8)
        exact = price_bachelier(-2, 1, 3, 1, .9, "PUT")
        self.assertAlmostEqual(value, exact, delta=.001)

    def test_invalid_grid_or_nonfinite_payoff_is_rejected(self):
        with self.assertRaises(ValueError):
            price_normal_quadrature(0, 1, 1, 1, lambda level: 1,
                                    grid_intervals=9, z_limit=8)
        with self.assertRaises(ValueError):
            price_normal_quadrature(0, 1, 1, 1,
                                    lambda level: float("nan"),
                                    grid_intervals=10, z_limit=8)

    def test_zero_volatility_cannot_return_infinite_discounted_price(self):
        with self.assertRaises(ValueError):
            price_normal_quadrature(0, 0, 1, 1e308, lambda level: 2,
                                    grid_intervals=2, z_limit=8)
