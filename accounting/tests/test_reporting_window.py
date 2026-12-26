"""报告期间窗口测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402
from server.reporting import reporting_window  # noqa: E402


ADMIN = {"username": "admin", "name": "管理员", "role": "admin"}
ACTIVE = ["H-2026-031", "H-2026-018", "H-2026-042", "H-2026-007"]


class ReportingWindowTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")

    def tearDown(self):
        self.conn.close()
        if os.path.exists(self.path):
            os.unlink(self.path)

    def test_default_window_is_asof_month(self):
        window = reporting_window(self.conn)
        self.assertEqual(window["period"], "2026-12")
        self.assertEqual(window["start"], "2026-12-01")
        self.assertEqual(window["end"], "2026-12-31")
        self.assertEqual(window["startMonth"], "2026-12")
        self.assertEqual(window["endMonth"], "2026-12")

    def test_set_reporting_period_moves_disclosure_month(self):
        service.set_reporting_period(self.conn, {
            "periodStart": "2026-07-01",
            "periodEnd": "2026-08-31",
            "period": "2026 年 7 月至 8 月",
        }, ADMIN)
        window = reporting_window(self.conn)
        self.assertEqual(window["start"], "2026-07-01")
        self.assertEqual(window["end"], "2026-08-31")
        self.assertEqual(window["label"], "2026 年 7 月至 8 月")
        self.assertEqual(window["period"], "2026-08")
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM disclosure_item WHERE period = '2026-08'").fetchone()[0], 9)

    def test_only_admin_can_change_reporting_period(self):
        with self.assertRaises(PermissionError):
            service.set_reporting_period(self.conn, {
                "periodStart": "2026-07-01", "periodEnd": "2026-08-31",
            }, self.accountant)

    def test_invalid_range_is_rejected(self):
        with self.assertRaises(ValueError):
            service.set_reporting_period(self.conn, {
                "periodStart": "2026-08-31", "periodEnd": "2026-07-01",
            }, ADMIN)

    def test_data_quality_and_closing_follow_custom_range(self):
        self.conn.execute("UPDATE valuation SET as_of = '2026-08-15'")
        self.conn.execute("UPDATE effectiveness_test SET test_date = '2026-08-15'")
        service.review_document(self.conn, "H-2026-042", self.reviewer)
        for rid in ACTIVE:
            service.generate_entries(self.conn, rid, self.accountant)
            service.review_entries(self.conn, rid, self.reviewer)
        self.conn.execute("UPDATE journal_entry SET period = '2026-08'")
        self.conn.execute("UPDATE reserve_ledger SET period = '2026-08'")
        self.conn.commit()
        service.set_reporting_period(self.conn, {
            "periodStart": "2026-07-01", "periodEnd": "2026-08-31",
            "period": "2026 年 7 月至 8 月",
        }, ADMIN)
        report = service.data_quality(self.conn)
        self.assertEqual(report["issueDetails"], [])
        self.assertEqual(report["summary"]["issues"], 0)
        checklist = service.closing_checklist(self.conn)
        self.assertEqual(checklist["status"], "ready")
        self.assertEqual(checklist["periodLabel"], "2026 年 7 月至 8 月")


if __name__ == "__main__":
    unittest.main()
