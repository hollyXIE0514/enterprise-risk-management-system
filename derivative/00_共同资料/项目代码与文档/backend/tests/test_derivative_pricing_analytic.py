"""Mathematical identities only; no RiskCase, company, or market fixtures."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_analytic import (
    price_bachelier,
    price_black76,
    price_spot_gbm,
)


class AnalyticOptionPricingTests(unittest.TestCase):
    def test_black76_at_the_money_matches_standard_normal_probability(self):
        # sigma*sqrt(T)=2 gives d1=1 and d2=-1, so C=2*Phi(1)-1.
        self.assertAlmostEqual(price_black76(1, 1, 2, 1, 1, "CALL"),
                               0.6826894921370859, places=14)

    def test_black76_put_call_parity_and_zero_volatility(self):
        call = price_black76(2, 1, 0.4, 0.5, 0.9, "CALL")
        put = price_black76(2, 1, 0.4, 0.5, 0.9, "PUT")
        self.assertAlmostEqual(call - put, 0.9, places=14)
        self.assertEqual(price_black76(2, 1, 0, 1, 0.9, "CALL"), 0.9)

    def test_black76_rejects_nonpositive_forward_without_model_substitution(self):
        with self.assertRaises(ValueError):
            price_black76(0, 1, 0.2, 1, 1, "CALL")

    def test_black76_atm_tiny_volatility_does_not_cancel_to_zero(self):
        expected = math.erf(1e-16 / (2 * math.sqrt(2)))
        self.assertAlmostEqual(price_black76(1, 1, 1e-16, 1, 1, "CALL"),
                               expected, delta=1e-30)

    def test_black76_near_atm_tiny_volatility_keeps_time_value(self):
        forward, strike, total_vol = 1 + 1e-15, 1, 1e-15
        m = math.log1p((forward - strike) / strike) / total_vol
        cdf = 0.5 * math.erfc(-m / math.sqrt(2))
        pdf = math.exp(-m * m / 2) / math.sqrt(2 * math.pi)
        # First-order small-vol integral; omitted term is O(total_vol**2).
        expected = (forward - strike) * cdf + forward * total_vol * pdf
        self.assertAlmostEqual(
            price_black76(forward, strike, total_vol, 1, 1, "CALL"),
            expected, delta=1e-20,
        )

    def test_bachelier_at_the_money_and_negative_forward(self):
        call = price_bachelier(0, 0, 1, 1, 1, "CALL")
        self.assertAlmostEqual(call, 1 / math.sqrt(2 * math.pi), places=14)
        self.assertAlmostEqual(
            price_bachelier(-1, 0, 1, 1, 1, "CALL") -
            price_bachelier(-1, 0, 1, 1, 1, "PUT"), -1, places=14,
        )

    def test_spot_gbm_parity_uses_explicit_carry(self):
        call = price_spot_gbm(1, 1, 0.1, 0.05, 0.4, 1, "CALL")
        put = price_spot_gbm(1, 1, 0.1, 0.05, 0.4, 1, "PUT")
        self.assertAlmostEqual(call - put,
                               math.exp(-0.05) - math.exp(-0.1), places=14)

    def test_invalid_numeric_or_option_side_is_rejected(self):
        for args in ((1, 1, float("nan"), 1, 1, "CALL"),
                     (1, 1, 0.2, -1, 1, "CALL"),
                     (1, 1, 0.2, 1, 0, "CALL"),
                     (1, 1, 0.2, 1, 1, "STRADDLE")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                price_black76(*args)


if __name__ == "__main__":
    unittest.main()
