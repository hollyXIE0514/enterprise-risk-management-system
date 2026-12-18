"""Brownian bridge extrema identities without enterprise or quote fixtures."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_continuous_lookback import (
    bridge_log_extremum,
    price_continuous_lookback,
)


class ContinuousLookbackTests(unittest.TestCase):
    def test_bridge_extremum_is_beyond_both_endpoints(self):
        peak = bridge_log_extremum(0, 0, 1, 1, 0.5, "MAX")
        trough = bridge_log_extremum(0, 0, 1, 1, 0.5, "MIN")
        self.assertAlmostEqual(peak, math.sqrt(-2 * math.log(0.5)) / 2)
        self.assertAlmostEqual(trough, -peak)

    def test_zero_volatility_has_exact_continuous_extrema(self):
        result = price_continuous_lookback(
            initial_level=1, strike=1, right="CALL", strike_kind="FIXED",
            volatility=0, drift_rate=math.log(2), time_grid=(0, 1),
            discount_factor=0.9, prior_extremum=None, paths=8, seed=3)
        self.assertAlmostEqual(result.value, 0.9)
        self.assertEqual(result.standard_error, 0)

    def test_seasoned_extremum_and_invalid_inputs(self):
        result = price_continuous_lookback(
            initial_level=1, strike=1, right="CALL", strike_kind="FIXED",
            volatility=0, drift_rate=0, time_grid=(0, 1),
            discount_factor=1, prior_extremum=2, paths=8, seed=3)
        self.assertEqual(result.value, 1)
        with self.assertRaises(ValueError):
            bridge_log_extremum(0, 0, 1, 1, 0, "MAX")
        with self.assertRaises(ValueError):
            price_continuous_lookback(
                initial_level=1, strike=1, right="CALL", strike_kind="SIDE",
                volatility=0, drift_rate=0, time_grid=(0, 1),
                discount_factor=1, prior_extremum=None, paths=8, seed=3)


if __name__ == "__main__":
    unittest.main()
