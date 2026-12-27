"""外币报表折算差额测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class TranslationTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_net_investment_translation_difference(self):
        service.create_net_investment(self.conn, {
            "name": "美国子公司净投资", "notional": 1000000,
            "currency": "USD", "inceptionSpot": "7.0000",
        }, self.user)
        report = service.translation_differences(self.conn, self.user)
        self.assertEqual(report["summary"]["count"], 1)
        row = report["rows"][0]
        self.assertEqual(row["currency"], "USD")
        self.assertAlmostEqual(row["inceptionRate"], 7.0, places=4)
        self.assertAlmostEqual(row["currentRate"], 7.05, places=4)
        self.assertAlmostEqual(row["translationDifference"], 50000.0, places=2)
        self.assertAlmostEqual(report["summary"]["translationDifference"], 50000.0, places=2)

    def test_translation_reconciliation_with_hedge_reserve(self):
        relation = service.create_net_investment(self.conn, {
            "name": "美国子公司净投资", "notional": 1000000,
            "currency": "USD", "inceptionSpot": "7.0000",
        }, self.user)
        service.sync_reserve_ledger(self.conn, relation["id"], "2026-12", -50000)
        self.conn.commit()
        result = service.translation_reconciliation(self.conn, self.user)
        row = result["rows"][0]
        self.assertEqual(row["status"], "balanced")
        self.assertAlmostEqual(row["netOciImpact"], 0.0, places=2)
        self.assertEqual(result["summary"]["balanced"], 1)


if __name__ == "__main__":
    unittest.main()
