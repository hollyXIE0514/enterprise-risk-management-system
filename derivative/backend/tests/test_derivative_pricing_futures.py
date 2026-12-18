"""Futures settlement identities with dimensionless, non-market values."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_futures import (FundingPeriod, FuturesMark,
                                            price_futures_marks)


class FuturesPricingTests(unittest.TestCase):
    def test_daily_variation_preserves_reversal_and_discounting(self):
        marks = (FuturesMark(0, 100, 1), FuturesMark(1, 110, .9),
                 FuturesMark(2, 105, .8))
        long = price_futures_marks(marks, "LONG", 2, 1)
        short = price_futures_marks(marks, "SHORT", 2, 1)
        self.assertEqual(tuple(x.amount for x in long.variation_cashflows), (20, -10))
        self.assertEqual(tuple(x.amount for x in short.variation_cashflows), (-20, 10))
        self.assertAlmostEqual(long.variation_present_value, 10)
        self.assertAlmostEqual(short.variation_present_value, -10)

    def test_explicit_funding_is_separate_from_variation(self):
        marks = (FuturesMark(0, 1, 1), FuturesMark(1, 1, 1))
        funding = (FundingPeriod(0, 1, 10, .1, .9),)
        result = price_futures_marks(marks, "LONG", 1, 1, funding)
        self.assertEqual(result.variation_present_value, 0)
        self.assertAlmostEqual(result.funding_cost_present_value, .9)
        self.assertAlmostEqual(result.net_present_value, -.9)

    def test_nonincreasing_marks_and_nonfinite_prices_are_rejected(self):
        for marks in ((FuturesMark(0, 1, 1), FuturesMark(0, 2, 1)),
                      (FuturesMark(0, 1, 1), FuturesMark(1, float("nan"), 1))):
            with self.subTest(marks=marks), self.assertRaises(ValueError):
                price_futures_marks(marks, "LONG", 1, 1)

    def test_funding_period_must_fit_mark_horizon(self):
        marks = (FuturesMark(0, 1, 1), FuturesMark(1, 1, 1))
        with self.assertRaises(ValueError):
            price_futures_marks(marks, "LONG", 1, 1,
                                (FundingPeriod(0, 2, 10, .1, 1),))
