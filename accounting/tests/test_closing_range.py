"""跨月关账和实际锁定测试。"""

from __future__ import annotations

import os
import sqlite3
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

    def _import_balanced(self, period, diff=0):
        """Import a GL balance that matches HAA for the month; optionally add diff to first line."""
        accounts = service.load_accounts()
        system = service._system_balances(self.conn, period)
        lines = ["期间,科目编码,科目名称,期初余额,本期借方,本期贷方,期末余额"]
        rows = []
        for role in service.GL_ROLES:
            acc = accounts[role]
            move = system.get(acc.name)
            if not move:
                continue
            rows.append([period, acc.code, acc.name, 0, float(move["debit"]), float(move["credit"]),
                         float(move["debit"] - move["credit"])])
        if not rows:
            acc = accounts["derivative"]
            rows.append([period, acc.code, acc.name, 0, 0, 0, 0])
        if diff:
            rows[0][6] += diff
        lines.extend(",".join(str(x) for x in row) for row in rows)
        service.import_gl(self.conn, period, service.parse_gl_csv("\n".join(lines) + "\n"), self.accountant)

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

    def test_prior_month_gl_difference_blocks_cross_month_close(self):
        self._import_balanced("2026-07", diff=100)
        self._import_balanced("2026-08")
        checklist = service.closing_checklist(self.conn)
        gl = next(c for c in checklist["checks"] if c["code"] == "gl")
        self.assertEqual(checklist["status"], "blocked")
        self.assertFalse(gl["passed"])
        self.assertIn("2026-07", gl["detail"])
        self.assertIn("衍生金融工具", gl["detail"])
        self.assertIn("100.00", gl["detail"])
        with self.assertRaises(ValueError):
            service.close_period(self.conn, self.reviewer)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM period_close").fetchone()[0], 0)

    def test_later_month_gl_difference_also_blocks(self):
        self._import_balanced("2026-07")
        self._import_balanced("2026-08", diff=100)
        checklist = service.closing_checklist(self.conn)
        gl = next(c for c in checklist["checks"] if c["code"] == "gl")
        self.assertEqual(checklist["status"], "blocked")
        self.assertIn("2026-08", gl["detail"])
        with self.assertRaises(ValueError):
            service.close_period(self.conn, self.reviewer)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM period_close").fetchone()[0], 0)

    def test_all_months_balanced_can_close_both_months(self):
        self._import_balanced("2026-07")
        self._import_balanced("2026-08")
        checklist = service.closing_checklist(self.conn)
        gl = next(c for c in checklist["checks"] if c["code"] == "gl")
        self.assertEqual((checklist["status"], gl["passed"]), ("ready", True))
        self.assertEqual(service.close_period(self.conn, self.reviewer)["lockedPeriods"],
                         ["2026-07", "2026-08"])

    def test_partial_import_is_reported_as_not_imported_not_balanced(self):
        self._import_balanced("2026-08")
        checklist = service.closing_checklist(self.conn)
        gl = next(c for c in checklist["checks"] if c["code"] == "gl")
        self.assertFalse(gl["passed"])
        self.assertEqual(gl["level"], "warn")
        self.assertIn("2026-07", gl["detail"])
        self.assertIn("未导入", gl["detail"])
        self.assertEqual(checklist["status"], "ready")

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

    def test_reopen_only_unlocks_locked_months_inside_current_window(self):
        service.close_period(self.conn, self.reviewer)
        self.conn.close()
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        service.set_reporting_period(self.conn, {
            "periodStart": "2026-08-01", "periodEnd": "2026-08-31",
            "period": "2026 年 8 月",
        }, ADMIN)
        checklist = service.closing_checklist(self.conn)
        self.assertEqual(checklist["lockedPeriods"], ["2026-08"])
        reopened = service.reopen_period(self.conn, self.reviewer, "只重开八月")
        self.assertEqual(reopened["lockedPeriods"], [])
        states = dict(self.conn.execute("SELECT period, status FROM period_close").fetchall())
        self.assertEqual(states, {"2026-07": "closed", "2026-08": "open"})
        from server import db
        self.assertIsNone(db.app_meta(self.conn, "periodAuditSnapshot:2026-07-01:2026-08-31"))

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
