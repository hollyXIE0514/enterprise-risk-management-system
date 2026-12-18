"""Dated path-payment identities without observed commodity data."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_event_cashflows import (
    FirstTouchRebate, price_lognormal_event_cashflows,
)


class EventCashflowTests(unittest.TestCase):
    def test_touch_rebate_uses_touch_date_discount(self):
        result = price_lognormal_event_cashflows(
            1, math.log(2), 0, (0, 1, 2), (1, .9, .8),
            FirstTouchRebate("UP", 1.5, 5, True, False),
            paths=2, seed=1)
        self.assertAlmostEqual(result.value, 4.5)
        self.assertEqual(result.standard_error, 0)

    def test_event_rule_sees_only_observed_prefix(self):
        seen = []

        def event(prefix):
            seen.append(len(prefix))
            return len(prefix)

        result = price_lognormal_event_cashflows(
            1, 0, 0, (0, 1, 2), (1, .9, .8), event,
            paths=2, seed=1)
        self.assertEqual(seen, [1, 2, 3, 1, 2, 3])
        self.assertAlmostEqual(result.value, 5.2)

    def test_prior_touch_cannot_pay_rebate_again(self):
        rule = FirstTouchRebate("UP", 1, 7, True, True)
        self.assertEqual(rule((1,)), 0)
        self.assertEqual(rule((1, 2)), 0)

    def test_wrong_discount_grid_and_nonfinite_payment_fail(self):
        with self.assertRaises(ValueError):
            price_lognormal_event_cashflows(1, 0, 0, (0, 1), (1,),
                                            lambda prefix: 1, paths=2, seed=1)
        with self.assertRaises(ValueError):
            price_lognormal_event_cashflows(1, 0, 0, (0, 1), (1, 1),
                                            lambda prefix: float("nan"),
                                            paths=2, seed=1)
