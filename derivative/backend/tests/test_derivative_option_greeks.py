"""Analytic derivative identities and factor-bucket isolation."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.option_greeks import (
    bachelier_greeks,
    black76_greeks,
    bucket_reprice,
)


class OptionGreekTests(unittest.TestCase):
    def test_black76_atm_closed_form_greeks(self):
        result = black76_greeks(1, 1, 1, 1, 1, "CALL")
        pdf = math.exp(-0.125) / math.sqrt(2 * math.pi)
        self.assertAlmostEqual(result.delta, 0.5 * math.erfc(-0.5 / math.sqrt(2)))
        self.assertAlmostEqual(result.gamma, pdf)
        self.assertAlmostEqual(result.vega, pdf)
        self.assertAlmostEqual(result.theta, -0.5 * pdf)

    def test_bachelier_allows_negative_forward_and_atm_identity(self):
        result = bachelier_greeks(-1, -1, 1, 1, 1, "PUT")
        pdf = 1 / math.sqrt(2 * math.pi)
        self.assertAlmostEqual(result.delta, -0.5)
        self.assertAlmostEqual(result.gamma, pdf)
        self.assertAlmostEqual(result.vega, pdf)
        self.assertAlmostEqual(result.theta, -0.5 * pdf)

    def test_zero_volatility_or_expiry_greek_limit_rejected(self):
        with self.assertRaises(ValueError):
            black76_greeks(1, 1, 0, 1, 1, "CALL")
        with self.assertRaises(ValueError):
            bachelier_greeks(0, 0, 1, 0, 1, "CALL")

    def test_black76_extreme_positive_ratio_stays_in_finite_domain(self):
        result = black76_greeks(1e-300, 1e300, .2, 1, 1, "CALL")
        self.assertEqual(result.price, 0)
        self.assertEqual(result.delta, 0)

    def test_bucket_reprice_bumps_only_selected_factor(self):
        result = bucket_reprice(
            lambda x: x["front"] ** 2 + 3 * x["back"],
            {"front": 2, "back": 1}, {"front": 0.01, "back": 0.01},
        )
        self.assertAlmostEqual(result["front"].first, 4)
        self.assertAlmostEqual(result["back"].first, 3)
        self.assertAlmostEqual(result["front"].second, 2)
        self.assertAlmostEqual(result["back"].second, 0)


if __name__ == "__main__":
    unittest.main()
