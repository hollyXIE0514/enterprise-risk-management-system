"""数据质量报告测试。"""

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


class QualityTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def _metric(self, report, code):
        return next(m for m in report["metrics"] if m["code"] == code)

    def test_clean_state(self):
        report = service.data_quality(self.conn)
        self.assertEqual(self._metric(report, "valuation")["rate"], 1.0)
        self.assertEqual(self._metric(report, "effectiveness")["rate"], 1.0)
        self.assertEqual(self._metric(report, "document")["done"], 3)
        self.assertEqual(self._metric(report, "entries")["done"], 0)
        self.assertEqual(len(report["issues"]), 4)
        self.assertTrue(report["market"]["ok"])

    def test_after_preparation(self):
        service.review_document(self.conn, "H-2026-042", self.reviewer)
        for rid in ACTIVE:
            service.generate_entries(self.conn, rid, self.accountant)
            service.review_entries(self.conn, rid, self.reviewer)

        report = service.data_quality(self.conn)
        for code in ("valuation", "effectiveness", "document", "entries", "reserve"):
            self.assertEqual(self._metric(report, code)["rate"], 1.0, code)
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["summary"]["healthy"], 4)

    def test_exception_queue_metadata(self):
        report = service.data_quality(self.conn)
        issues = [i for i in report["issueDetails"] if i["relationId"] == "H-2026-042"]
        self.assertTrue(any(i["code"] == "DOCUMENT" and i["severity"] == "warn" for i in issues))
        self.assertTrue(any(i["code"] == "ENTRIES" and i["severity"] == "block" for i in issues))

    def test_quality_exceptions_wrapper(self):
        data = service.quality_exceptions(self.conn)
        self.assertEqual(data["summary"]["exceptions"], len(data["exceptions"]))
        self.assertTrue(data["exceptions"])

    def test_gl_not_imported_is_quality_exception(self):
        report = service.data_quality(self.conn)
        self.assertFalse(report["gl"]["imported"])
        self.assertTrue(report["glExceptions"])
        self.assertEqual(report["glExceptions"][0]["code"], "GL_NOT_IMPORTED")

    def test_issue_details(self):
        report = service.data_quality(self.conn)
        issue = next(i for i in report["issues"] if i["relationId"] == "H-2026-042")
        self.assertIn("备忘录", issue["missing"])
        self.assertIn("凭证", issue["missing"])


if __name__ == "__main__":
    unittest.main()
