"""Signed accounting identities, not a fabricated enterprise case."""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.derivative.cashflow_ledger import Cashflow
from app.derivative.enterprise_pnl import calculate_enterprise_pnl


DAY = date(2030, 1, 2)


def flow(identity, category, amount):
    return Cashflow(identity, "algebra", DAY, "UNIT", category, amount)


class EnterprisePnlTests(unittest.TestCase):
    def test_baseline_includes_existing_hedge_and_new_costs_once(self):
        result = calculate_enterprise_pnl((
            flow("business", "BUSINESS", -8),
            flow("old", "EXISTING_PROTECTION", 3),
            flow("new", "NEW_STRATEGY", 6),
            flow("premium", "PREMIUM", -1),
            flow("fee", "FEE", -0.5),
            flow("funding", "FUNDING", -0.5),
        ))
        self.assertEqual(result.baseline_net, -5)
        self.assertEqual(result.adopted_net, -1)
        self.assertEqual(result.incremental_change, 4)
        self.assertEqual(result.category_totals["PREMIUM"], -1)

    def test_sale_receipt_and_purchase_payment_keep_opposite_signs(self):
        sale = calculate_enterprise_pnl((flow("sale", "BUSINESS", 2),))
        purchase = calculate_enterprise_pnl((flow("purchase", "BUSINESS", -2),))
        self.assertEqual(sale.adopted_net, 2)
        self.assertEqual(purchase.adopted_net, -2)

    def test_missing_business_and_duplicate_cost_rejected(self):
        with self.assertRaises(ValueError):
            calculate_enterprise_pnl((flow("premium", "PREMIUM", -1),))
        with self.assertRaises(ValueError):
            calculate_enterprise_pnl((flow("a", "BUSINESS", 1),
                                      flow("a", "PREMIUM", -1)))


if __name__ == "__main__":
    unittest.main()
