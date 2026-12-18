"""Decision-time option identities using dimensionless mathematical inputs."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_nested_options import (
    price_compound_black76, price_simple_chooser_black76,
)


class NestedOptionTests(unittest.TestCase):
    def test_time_zero_chooser_selects_more_valuable_right(self):
        result = price_simple_chooser_black76(
            initial_forward=100, strike=110, volatility=0, choice_time=0,
            expiry_time=1, discount_factor_choice=1,
            discount_factor_expiry=.9, paths=2, seed=3)
        self.assertAlmostEqual(result.value, 9)
        self.assertEqual(result.standard_error, 0)

    def test_zero_volatility_compound_uses_inner_value_at_outer_expiry(self):
        result = price_compound_black76(
            initial_forward=120, inner_strike=100, outer_strike=10,
            inner_right="CALL", outer_right="CALL", volatility=0,
            outer_expiry=1, inner_expiry=2, discount_factor_outer=.9,
            discount_factor_inner=.8, paths=2, seed=4)
        self.assertAlmostEqual(result.value, 7)

    def test_chooser_does_not_use_expiry_level_to_choose_at_earlier_date(self):
        result = price_simple_chooser_black76(
            initial_forward=100, strike=100, volatility=.2, choice_time=.5,
            expiry_time=1, discount_factor_choice=1,
            discount_factor_expiry=1, paths=500, seed=2)
        self.assertGreater(result.value, 0)
        self.assertLess(result.value, 20)

    def test_invalid_event_order_and_discount_are_rejected(self):
        common = dict(initial_forward=100, strike=100, volatility=.2,
                      choice_time=2, expiry_time=1,
                      discount_factor_choice=1, discount_factor_expiry=1,
                      paths=2, seed=1)
        with self.assertRaises(ValueError):
            price_simple_chooser_black76(**common)
        with self.assertRaises(ValueError):
            price_compound_black76(
                initial_forward=100, inner_strike=100, outer_strike=5,
                inner_right="CALL", outer_right="CALL", volatility=.2,
                outer_expiry=1, inner_expiry=2, discount_factor_outer=0,
                discount_factor_inner=1, paths=2, seed=1)
