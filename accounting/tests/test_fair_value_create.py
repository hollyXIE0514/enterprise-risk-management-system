"""公允价值套期创建测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class FairValueCreateTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_create_fair_value_on_liability(self):
        rel = service.create_relation(self.conn, {
            "exposureId": "EXP-2026-003",
            "hedgeType": "fair_value",
            "type": "互换",
            "notional": 50000000,
            "rate": "固定 3.20%",
            "amortRate": "0.05",
            "amortMonths": "12",
            "counterparty": "中国工商银行",
        }, "陈可")
        self.assertEqual(rel["type"], "fair_value")
        self.assertEqual(rel["hedged"]["kind"], "已确认负债")
        self.assertEqual(rel["instrument"]["kind"], "互换")
        self.assertEqual(rel["status"], "pending")

    def test_fair_value_requires_recognized_item(self):
        with self.assertRaises(ValueError):
            service.create_relation(self.conn, {
                "exposureId": "EXP-2026-001",
                "hedgeType": "fair_value",
                "type": "远期",
                "notional": 1000000,
            }, "陈可")


if __name__ == "__main__":
    unittest.main()
