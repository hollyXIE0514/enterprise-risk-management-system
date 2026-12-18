"""储备台账导出测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class ReserveExportTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_cash_flow_reserve_csv(self):
        service.generate_entries(self.conn, "H-2026-031", self.user)
        text = service.reserve_csv(self.conn, "H-2026-031")
        self.assertIn("期间,期初余额,本期增加,本期转出,期末余额", text)
        self.assertIn("2026-12", text)
        self.assertEqual(len(text.strip().splitlines()), 2)

    def test_no_ledger_raises(self):
        with self.assertRaises(ValueError):
            service.reserve_csv(self.conn, "H-2026-031")

    def test_fair_value_has_no_ledger(self):
        with self.assertRaises(ValueError):
            service.reserve_csv(self.conn, "H-2026-042")


if __name__ == "__main__":
    unittest.main()
