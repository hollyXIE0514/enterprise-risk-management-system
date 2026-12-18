"""Linear commodity cash-flow identities without observed market records."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_linear import (
    LinearPeriod,
    price_forward_settlement,
    price_linear_periods,
)


class LinearPricingTests(unittest.TestCase):
    def test_forward_long_and_short_are_exact_opposites(self):
        long = price_forward_settlement(
            forward_price=2, delivery_price=1, quantity=2,
            contract_multiplier=3, discount_factor=0.9, payment_time=1,
            position_side="LONG",
        )
        short = price_forward_settlement(
            forward_price=2, delivery_price=1, quantity=2,
            contract_multiplier=3, discount_factor=0.9, payment_time=1,
            position_side="SHORT",
        )
        self.assertAlmostEqual(long.present_value, 5.4)
        self.assertAlmostEqual(short.present_value, -5.4)
        self.assertEqual(long.cashflows[0].amount, 6)

    def test_swap_value_reconciles_with_each_discounted_period(self):
        periods = (
            LinearPeriod(1, 2, 1, 2, 1, 0.9),
            LinearPeriod(2, 3, 1, 2, 1, 0.8),
        )
        result = price_linear_periods(periods, position_side="RECEIVE_FIRST")
        self.assertEqual(tuple(x.amount for x in result.cashflows), (2, 4))
        self.assertAlmostEqual(result.present_value, 5)
        self.assertAlmostEqual(sum(x.present_value for x in result.cashflows),
                               result.present_value)

    def test_basis_leg_can_reverse_direction_without_new_formula(self):
        periods = (LinearPeriod(1, 1.5, 2, 1, 1, 1),)
        receive_first = price_linear_periods(periods, "RECEIVE_FIRST")
        pay_first = price_linear_periods(periods, "PAY_FIRST")
        self.assertEqual(receive_first.present_value, -0.5)
        self.assertEqual(pay_first.present_value, 0.5)

    def test_distinct_cashflows_may_share_a_payment_time(self):
        periods = (
            LinearPeriod(1, 2, 1, 1, 1, 1),
            LinearPeriod(1, 3, 1, 1, 1, 1),
        )
        result = price_linear_periods(periods, "RECEIVE_FIRST")
        self.assertEqual(result.present_value, 3)
        self.assertEqual(len(result.cashflows), 2)

    def test_invalid_quantity_discount_or_period_order_is_rejected(self):
        with self.assertRaises(ValueError):
            price_forward_settlement(1, 1, -1, 1, 1, 1, "LONG")
        with self.assertRaises(ValueError):
            price_linear_periods((LinearPeriod(1, 1, 1, 1, 1, 0),),
                                 "RECEIVE_FIRST")
        with self.assertRaises(ValueError):
            price_linear_periods((LinearPeriod(2, 1, 0, 1, 1, 1),
                                  LinearPeriod(1, 1, 0, 1, 1, 1)),
                                 "RECEIVE_FIRST")


if __name__ == "__main__":
    unittest.main()
