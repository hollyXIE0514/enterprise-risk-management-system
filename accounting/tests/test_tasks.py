"""月末关账任务测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service, tasks  # noqa: E402


class MonthEndTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_dry_run_does_not_write(self):
        result = tasks.month_end(self.conn, self.accountant, dry_run=True)
        self.assertEqual(result["generated"], [])
        self.assertTrue(all(s["status"] in ("planned", "skipped") for s in result["steps"] if s["tool"] == "generate_entries"))
        count = self.conn.execute("SELECT COUNT(*) FROM journal_entry").fetchone()[0]
        self.assertEqual(count, 0)

    def test_run_generates_drafts(self):
        result = tasks.month_end(self.conn, self.accountant)
        self.assertEqual(result["summary"]["generated"], 4)
        self.assertEqual(result["status"], "blocked")
        codes = {b["code"] for b in result["blockers"]}
        self.assertIn("entries", codes)
        self.assertIn("document", codes)

        count = self.conn.execute("SELECT COUNT(*) FROM journal_entry").fetchone()[0]
        self.assertEqual(count, 5)  # 042 公允价值套期生成两张凭证

    def test_second_run_skips_existing(self):
        tasks.month_end(self.conn, self.accountant)
        result = tasks.month_end(self.conn, self.accountant)
        self.assertEqual(result["summary"]["generated"], 0)

    def test_last_run_recorded(self):
        tasks.month_end(self.conn, self.accountant)
        last = tasks.last_run(self.conn)
        self.assertEqual(last["task"], "month_end")
        self.assertEqual(last["period"], "2026-12")
        self.assertTrue(last["createdAt"])

    def test_after_review_ready(self):
        tasks.month_end(self.conn, self.accountant)
        service.review_document(self.conn, "H-2026-042", self.reviewer)
        for rid in ("H-2026-031", "H-2026-018", "H-2026-042", "H-2026-007"):
            service.review_entries(self.conn, rid, self.reviewer)
        result = tasks.month_end(self.conn, self.accountant)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["summary"]["blockers"], 0)


if __name__ == "__main__":
    unittest.main()
