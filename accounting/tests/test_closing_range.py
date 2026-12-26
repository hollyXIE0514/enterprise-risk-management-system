"""跨月关账和实际锁定测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402

ADMIN = {"username": "admin", "name": "管理员", "role": "admin"}
ACTIVE = ["H-2026-031", "H-2026-018", "H-2026-042", "H-2026-007"]


class ClosingRangeTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")
        service.review_document(self.conn, "H-2026-042", self.reviewer)
        for rid in ACTIVE:
            service.generate_entries(self.conn, rid, self.accountant)
            service.review_entries(self.conn, rid, self.reviewer)
        self.conn.execute("UPDATE valuation SET as_of = '2026-08-15'")
        self.conn.execute("UPDATE effectiveness_test SET test_date = '2026-08-15'")
        self.conn.execute("UPDATE journal_entry SET period = '2026-08', entry_date = '2026-08-15'")
        self.conn.execute("UPDATE reserve_ledger SET period = '2026-08'")
        self.conn.commit()
        service.set_reporting_period(self.conn, {
            "periodStart": "2026-07-01", "periodEnd": "2026-08-31",
            "period": "2026 年 7 月至 8 月",
        }, ADMIN)

    def tearDown(self):
        self.conn.close()
        if os.path.exists(self.path):
            os.unlink(self.path)

    def test_closing_locks_all_covered_months(self):
        checklist = service.closing_checklist(self.conn)
        self.assertEqual(checklist["status"], "ready")
        self.assertEqual(checklist["coveredMonths"], ["2026-07", "2026-08"])
        result = service.close_period(self.conn, self.reviewer)
        self.assertEqual(result["status"], "closed")
        self.assertEqual(result["lockedPeriods"], ["2026-07", "2026-08"])
        rows = self.conn.execute("SELECT period, status FROM period_close ORDER BY period").fetchall()
        self.assertEqual([(r["period"], r["status"]) for r in rows],
                         [("2026-07", "closed"), ("2026-08", "closed")])
        with self.assertRaises(ValueError):
            service.generate_entries(self.conn, "H-2026-031", self.accountant)

    def test_shrinking_range_shows_blockers_separately_from_locked_months(self):
        service.close_period(self.conn, self.reviewer)
        service.set_reporting_period(self.conn, {
            "periodStart": "2026-08-20", "periodEnd": "2026-08-31",
            "period": "2026 年 8 月 20 日至 31 日",
        }, ADMIN)
        checklist = service.closing_checklist(self.conn)
        self.assertEqual(checklist["lockedPeriods"], ["2026-08"])
        self.assertEqual(checklist["status"], "blocked")
        self.assertGreater(checklist["summary"]["blocked"], 0)
        self.assertFalse(checklist["rangeValid"])
        with self.assertRaises(ValueError):
            service.close_period(self.conn, self.reviewer)

    def test_close_is_atomic_when_one_month_fails(self):
        self.conn.execute(
            """CREATE TRIGGER fail_july_close BEFORE INSERT ON period_close
               WHEN NEW.period = '2026-07' BEGIN SELECT RAISE(ABORT, '模拟七月锁定失败'); END"""
        )
        self.conn.commit()
        with self.assertRaises(Exception):
            service.close_period(self.conn, self.reviewer)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM period_close").fetchone()[0], 0)
        self.conn.execute("DROP TRIGGER fail_july_close")
        self.conn.commit()
        self.assertEqual(service.close_period(self.conn, self.reviewer)["status"], "closed")


if __name__ == "__main__":
    unittest.main()
