"""关系修改测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class UpdateRelationTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_update_ratio_and_notional(self):
        rel = service.update_relation(self.conn, "H-2026-007", {
            "instrumentNotional": 800000,
            "endDate": "2027-02-28",
            "counterparty": "中国银行宁波分行",
            "reason": "补充工具覆盖",
        }, self.accountant)
        self.assertAlmostEqual(rel["ratio"], 1.0, places=4)
        self.assertEqual(rel["instrument"]["notional"], 800000.0)
        self.assertEqual(rel["docStatus"], "待复核")
        self.assertIn("800,000", rel["instrument"]["notionalLabel"])

    def test_terminated_rejected(self):
        with self.assertRaises(ValueError):
            service.update_relation(self.conn, "H-2025-096", {"instrumentNotional": 1}, self.accountant)

    def test_reviewed_entries_rejected(self):
        service.generate_entries(self.conn, "H-2026-031", self.accountant)
        service.review_entries(self.conn, "H-2026-031", self.reviewer)
        with self.assertRaises(ValueError):
            service.update_relation(self.conn, "H-2026-031", {"instrumentNotional": 900000}, self.accountant)

    def test_invalid_end_date(self):
        with self.assertRaises(ValueError):
            service.update_relation(self.conn, "H-2026-007", {"endDate": "2020-01-01"}, self.accountant)

    def test_zero_notional(self):
        with self.assertRaises(ValueError):
            service.update_relation(self.conn, "H-2026-007", {"instrumentNotional": 0}, self.accountant)


if __name__ == "__main__":
    unittest.main()
