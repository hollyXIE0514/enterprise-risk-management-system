"""Payoff and date arithmetic only; no contract or market fixture."""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.pricing_path import FixedAsianPayoff
from app.derivative.settlement_cashflows import (
    PremiumEvent,
    SettlementEvent,
    settle_payoff_events,
)


A, B, C = date(2030, 1, 1), date(2030, 1, 2), date(2030, 1, 3)


class SettlementCashflowTests(unittest.TestCase):
    def test_asian_event_scales_and_dates_payoff(self):
        rule = FixedAsianPayoff("CALL", 2, (0, 1))
        event = SettlementEvent("e", "term", 1, C, "LONG", 3, 2, rule)
        result = settle_payoff_events((2, 4), (A, B), (event,), "UNIT")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].amount, 6)
        self.assertEqual(result[0].payment_date, C)

    def test_interim_prefix_and_short_position_and_premium_once(self):
        event = SettlementEvent("event", "term", 0, B, "SHORT", 2, 1,
                                lambda prefix: prefix[-1])
        result = settle_payoff_events(
            (3, 5), (A, B), (event,), "UNIT",
            premiums=(PremiumEvent("premium", "term", A, 1),),
        )
        self.assertEqual(tuple(x.amount for x in result), (-6, 1))
        self.assertEqual(tuple(x.category for x in result),
                         ("NEW_STRATEGY", "PREMIUM"))

    def test_invalid_event_state_date_and_duplicate_id_rejected(self):
        valid = SettlementEvent("same", "term", 0, B, "LONG", 1, 1,
                                lambda prefix: 1)
        invalid = (
            SettlementEvent("a", "term", 2, C, "LONG", 1, 1,
                            lambda prefix: 1),
            SettlementEvent("a", "term", 1, A, "LONG", 1, 1,
                            lambda prefix: 1),
        )
        for event in invalid:
            with self.subTest(event=event), self.assertRaises(ValueError):
                settle_payoff_events((1, 2), (A, B), (event,), "UNIT")
        with self.assertRaises(ValueError):
            settle_payoff_events((1, 2), (A, B), (valid,), "UNIT",
                                 premiums=(PremiumEvent("same", "term", A, 1),))


if __name__ == "__main__":
    unittest.main()
