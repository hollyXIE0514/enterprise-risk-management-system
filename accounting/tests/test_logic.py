"""类型推荐与期末流水线测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, designation, period, service  # noqa: E402


class LogicTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_forecast_recommends_cash_flow(self):
        result = designation.recommend(self.conn, "EXP-2026-001")
        self.assertEqual(result["hedgeType"], "cash_flow")
        self.assertEqual(result["method"], "dollar_offset")

    def test_floating_liability_recommends_cash_flow(self):
        result = designation.recommend(self.conn, "EXP-2026-003")
        self.assertEqual(result["hedgeType"], "cash_flow")

    def test_commodity_asset_recommends_fair_value_regression(self):
        result = designation.recommend(self.conn, "EXP-2026-004", "futures")
        self.assertEqual(result["hedgeType"], "fair_value")
        self.assertEqual(result["method"], "regression")

    def test_option_recommends_hypothetical(self):
        result = designation.recommend(self.conn, "EXP-2026-001", "option")
        self.assertEqual(result["method"], "hypothetical_derivative")

    def test_pipeline_before_and_after(self):
        before = period.pipeline(self.conn, self.accountant)
        self.assertEqual(before["stages"][1]["done"], 4)
        self.assertEqual(before["stages"][2]["done"], 0)

        after = period.pipeline(self.conn, self.accountant, execute=True)
        self.assertTrue(after["executed"])
        self.assertEqual(after["stages"][2]["done"], 4)
        self.assertEqual(after["stages"][3]["done"], 0)
        again = period.pipeline(self.conn, self.accountant, execute=True)
        self.assertEqual(again["executed"], [])


if __name__ == "__main__":
    unittest.main()
