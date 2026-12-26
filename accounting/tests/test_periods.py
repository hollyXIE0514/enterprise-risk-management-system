"""期间历史与期间重开测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, seed_scenario, service  # noqa: E402


class PeriodTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path, demo=False, admin_password="demo1234")
        seed_scenario.apply(self.conn)
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_period_history_and_reopen(self):
        before = service.periods(self.conn)
        self.assertEqual(before["current"], "2026-12")
        self.assertEqual(before["summary"]["periods"], 1)
        self.assertEqual(before["periods"][0]["status"], "open")

        service.close_period(self.conn, self.reviewer)
        closed = service.periods(self.conn)
        self.assertEqual(closed["periods"][0]["status"], "closed")
        self.assertEqual(closed["periods"][0]["closedBy"], "wangmin")

        service.reopen_period(self.conn, self.reviewer, "期末调整")
        opened = service.periods(self.conn)
        self.assertEqual(opened["periods"][0]["status"], "open")


if __name__ == "__main__":
    unittest.main()
