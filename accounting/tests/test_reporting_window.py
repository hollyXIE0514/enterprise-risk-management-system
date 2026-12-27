"""报告期间窗口测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from unittest.mock import patch  # noqa: E402

from server import auth, db, period, service  # noqa: E402
from server.reporting import ensure_reporting_period, reporting_window  # noqa: E402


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

    def test_derived_period_uses_valuation_range_and_waits_for_confirmation(self):
        self.assertTrue(ensure_reporting_period(self.conn))
        window = reporting_window(self.conn)
        self.assertEqual((window["start"], window["end"]), ("2026-12-01", "2026-12-31"))
        self.assertFalse(window["confirmed"])
        self.assertFalse(service.closing_checklist(self.conn)["periodConfirmed"])
        self.assertFalse(ensure_reporting_period(self.conn))
        self._set_window("2026-12-01", "2026-12-31")
        self.assertTrue(reporting_window(self.conn)["confirmed"])
        self.assertFalse(ensure_reporting_period(self.conn), "reopen must preserve explicit settings")
        self.assertEqual(reporting_window(self.conn)["start"], "2026-12-01")

    def test_explicit_task_period_is_preferred(self):
        self.assertTrue(ensure_reporting_period(self.conn, {
            "periodStart": "2026-07-01", "periodEnd": "2026-08-31",
            "period": "2026 年 7 月至 8 月",
        }))
        window = reporting_window(self.conn)
        self.assertEqual((window["start"], window["end"]), ("2026-07-01", "2026-08-31"))
        self.assertTrue(window["confirmed"])

    def test_switch_period_preserves_closed_disclosure_and_seeds_new_month(self):
        self.conn.execute(
            "UPDATE disclosure_item SET value_text = ?, checked = 0 WHERE period = '2026-12' AND code = 'D-01'",
            ("人工说明：八月的披露判断",),
        )
        self.conn.commit()
        self._set_window("2027-01-01", "2027-01-31")
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM disclosure_item WHERE period = '2026-12'").fetchone()[0], 9)
        row = self.conn.execute(
            "SELECT value_text, checked FROM disclosure_item WHERE period = '2026-12' AND code = 'D-01'"
        ).fetchone()
        self.assertEqual((row["value_text"], row["checked"]), ("人工说明：八月的披露判断", 0))
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM disclosure_item WHERE period = '2027-01'").fetchone()[0], 9)
        # 只缺一项时，只补这一项；不重复、不覆盖手工内容。
        self.conn.execute("DELETE FROM disclosure_item WHERE period = '2027-01' AND code = 'D-05'")
        self.conn.commit()
        from server.disclosure_template import seed_disclosure_template
        self.assertEqual(seed_disclosure_template(self.conn, "2027-01"), 1)
        self.assertEqual(seed_disclosure_template(self.conn, "2027-01"), 0)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM disclosure_item WHERE period = '2027-01'").fetchone()[0], 9)
        self.conn.commit()
        self._set_window("2026-12-01", "2026-12-31")
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM disclosure_item WHERE period = '2026-12'").fetchone()[0], 9)
        self.assertEqual(len(service.bootstrap(self.conn)["disclosure"]), 9)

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

    def _set_window(self, start, end):
        service.set_reporting_period(self.conn, {"periodStart": start, "periodEnd": end}, ADMIN)

    def test_out_of_window_data_is_excluded_even_with_existing_records(self):
        self._set_window("2026-08-20", "2026-08-31")
        tests_before = self.conn.execute("SELECT COUNT(*) FROM effectiveness_test").fetchone()[0]
        entries_before = self.conn.execute("SELECT COUNT(*) FROM journal_entry").fetchone()[0]
        result = period.pipeline(self.conn, self.accountant, execute=True)
        stages = {s["key"]: s["done"] for s in result["stages"]}
        self.assertEqual(stages["valuation"], 0)
        self.assertEqual(stages["test"], 0)
        self.assertEqual(stages["entries"], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM effectiveness_test").fetchone()[0], tests_before)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM journal_entry").fetchone()[0], entries_before)
        self.assertEqual(service.audit_package(self.conn, "period")["relations"], [])

    def test_start_and_end_day_are_included(self):
        self._set_window("2026-12-31", "2026-12-31")
        result = period.pipeline(self.conn, self.accountant)
        stages = {s["key"]: s["done"] for s in result["stages"]}
        self.assertEqual(stages["valuation"], 4)
        self.assertEqual(stages["test"], 4)

    def test_pipeline_rolls_back_tests_when_a_later_step_fails(self):
        self.conn.execute("DELETE FROM effectiveness_test")
        self.conn.commit()
        with patch.object(service, "generate_entries", side_effect=RuntimeError("模拟后续步骤失败")):
            with self.assertRaises(RuntimeError):
                period.pipeline(self.conn, self.accountant, execute=True)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM effectiveness_test").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM journal_entry").fetchone()[0], 0)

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
