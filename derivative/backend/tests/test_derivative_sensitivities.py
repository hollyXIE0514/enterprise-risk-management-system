"""Dimensionless derivatives and independent Black-76 identity checks."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_analytic import price_black76
from app.derivative.sensitivities import (
    LegSensitivity,
    aggregate_sensitivities,
    finite_difference,
)


class SensitivityTests(unittest.TestCase):
    def test_quadratic_first_and_second_derivatives(self):
        result = finite_difference(lambda x: x["x"] ** 2 + 3 * x["y"],
                                   {"x": 2.0, "y": 1.0}, "x", 0.01)
        self.assertAlmostEqual(result.base_value, 7.0)
        self.assertAlmostEqual(result.first, 4.0, places=10)
        self.assertAlmostEqual(result.second, 2.0, places=8)
        self.assertAlmostEqual(result.refinement_error, 0.0, places=10)

    def test_black76_atm_forward_delta_matches_normal_cdf(self):
        sigma = 0.2
        result = finite_difference(
            lambda x: price_black76(x["forward"], 1, sigma, 1, 1, "CALL"),
            {"forward": 1.0}, "forward", 1e-4,
        )
        expected = 0.5 * math.erfc(-sigma / (2 * math.sqrt(2)))
        self.assertAlmostEqual(result.first, expected, delta=1e-5)

    def test_invalid_bump_and_factor_domain_rejected(self):
        pricer = lambda x: math.log(x["x"])
        for factors, bump in (({"x": 1.0}, 0), ({"x": 0.01}, 0.1),
                              ({"x": float("nan")}, 0.001)):
            with self.subTest(factors=factors, bump=bump), self.assertRaises(ValueError):
                finite_difference(pricer, factors, "x", bump)

    def test_explicit_forward_scheme_handles_lower_domain_boundary(self):
        result = finite_difference(lambda x: math.log(x["x"]),
                                   {"x": 0.01}, "x", 0.1,
                                   scheme="FORWARD")
        self.assertGreater(result.first, 0)
        self.assertIsNone(result.second)

    def test_nonfinite_repricing_rejected(self):
        with self.assertRaises(ValueError):
            finite_difference(lambda x: float("inf"), {"x": 1}, "x", 0.1)

    def test_signed_scaled_legs_aggregate_by_factor(self):
        result = aggregate_sensitivities((
            LegSensitivity("a", "forward", "LONG", 2, 3, 0.5, 0.1),
            LegSensitivity("b", "forward", "SHORT", 1, 2, 0.25, 0.05),
        ))
        self.assertAlmostEqual(result["forward"].first, 2.5)
        self.assertAlmostEqual(result["forward"].second, 0.5)


if __name__ == "__main__":
    unittest.main()
