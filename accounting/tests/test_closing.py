"""期末关账清单测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402

ACTIVE = ["H-2026-031", "H-2026-018", "H-2026-042", "H-2026-007"]


class ClosingTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def _prepare(self):
        service.review_document(self.conn, "H-2026-042", self.reviewer)
        for rid in ACTIVE:
            service.generate_entries(self.conn, rid, self.accountant)
            service.review_entries(self.conn, rid, self.reviewer)

    def test_clean_state_is_blocked(self):
        checklist = service.closing_checklist(self.conn)
        self.assertEqual(checklist["status"], "blocked")
        by_code = {c["code"]: c for c in checklist["checks"]}
        self.assertFalse(by_code["entries"]["passed"])
        self.assertFalse(by_code["reserve"]["passed"])
        self.assertFalse(by_code["document"]["passed"])
        self.assertTrue(by_code["valuation"]["passed"])
        self.assertTrue(by_code["market"]["passed"])

    def test_blocking_items_resolved(self):
        self._prepare()
        checklist = service.closing_checklist(self.conn)
        self.assertEqual(checklist["status"], "ready")
        self.assertEqual(checklist["summary"]["blocked"], 0)

    def test_close_period(self):
        self._prepare()
        result = service.close_period(self.conn, self.reviewer)
        self.assertEqual(result["status"], "closed")
        self.assertEqual(result["closedBy"], "wangmin")

        with self.assertRaises(ValueError):
            service.close_period(self.conn, self.reviewer)

    def test_close_blocked_without_entries(self):
        with self.assertRaises(ValueError):
            service.close_period(self.conn, self.reviewer)

    def test_review_document_twice(self):
        service.review_document(self.conn, "H-2026-042", self.reviewer)
        with self.assertRaises(ValueError):
            service.review_document(self.conn, "H-2026-042", self.reviewer)

    def test_market_warning_does_not_block(self):
        self.conn.execute("UPDATE market_data SET as_of = '2026-11-30'")
        self.conn.commit()
        self._prepare()
        checklist = service.closing_checklist(self.conn)
        by_code = {c["code"]: c for c in checklist["checks"]}
        self.assertFalse(by_code["market"]["passed"])
        self.assertEqual(by_code["market"]["level"], "warn")
        self.assertEqual(checklist["status"], "ready")


if __name__ == "__main__":
    unittest.main()
