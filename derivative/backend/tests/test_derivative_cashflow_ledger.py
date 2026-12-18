"""Accounting identities only; no enterprise or market fixture."""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.cashflow_ledger import Cashflow, summarize_cashflows


DAY_A = date(2030, 1, 2)
DAY_B = date(2030, 2, 2)


class CashflowLedgerTests(unittest.TestCase):
    def test_dated_signed_flows_reconcile_with_present_value(self):
        flows = (
            Cashflow("a", "rule-a", DAY_A, "UNIT", "BUSINESS", 3),
            Cashflow("b", "rule-b", DAY_A, "UNIT", "PREMIUM", -1),
            Cashflow("c", "rule-c", DAY_B, "UNIT", "NEW_STRATEGY", 4),
        )
        result = summarize_cashflows(flows, {DAY_A: 1, DAY_B: 0.5})
        self.assertEqual(result.currency, "UNIT")
        self.assertEqual(result.nominal_total, 6)
        self.assertEqual(result.present_value, 4)
        self.assertEqual(tuple((x.payment_date, x.amount, x.present_value)
                               for x in result.dated_totals),
                         ((DAY_A, 2, 2), (DAY_B, 4, 2)))

    def test_duplicate_flow_identity_rejected(self):
        flows = (
            Cashflow("same", "a", DAY_A, "UNIT", "BUSINESS", 1),
            Cashflow("same", "b", DAY_B, "UNIT", "BUSINESS", 2),
        )
        with self.assertRaises(ValueError):
            summarize_cashflows(flows, {DAY_A: 1, DAY_B: 1})

    def test_missing_discount_or_mixed_currency_rejected(self):
        one = Cashflow("a", "rule-a", DAY_A, "UNIT", "BUSINESS", 1)
        two = Cashflow("b", "rule-b", DAY_B, "OTHER", "BUSINESS", 1)
        with self.assertRaises(ValueError):
            summarize_cashflows((one,), {})
        with self.assertRaises(ValueError):
            summarize_cashflows((one, two), {DAY_A: 1, DAY_B: 1})

    def test_invalid_date_category_and_nonfinite_amount_rejected(self):
        for flow in (
            Cashflow("a", "s", "2030-01-02", "UNIT", "BUSINESS", 1),
            Cashflow("a", "s", DAY_A, "UNIT", "UNKNOWN", 1),
            Cashflow("a", "s", DAY_A, "UNIT", "BUSINESS", float("nan")),
        ):
            with self.subTest(flow=flow), self.assertRaises(ValueError):
                summarize_cashflows((flow,), {DAY_A: 1})


if __name__ == "__main__":
    unittest.main()
