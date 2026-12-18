"""待办中心测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class InboxTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_accountant_data_items(self):
        box = service.inbox(self.conn, self.accountant)
        self.assertEqual(box["summary"]["review"], 0)
        self.assertEqual(box["summary"]["data"], 7)  # 4 缺凭证 + 3 缺台账
        self.assertTrue(all(i["kind"] == "data" for i in box["items"]))

    def test_reviewer_review_items(self):
        box = service.inbox(self.conn, self.reviewer)
        self.assertEqual(box["summary"]["data"], 0)
        self.assertEqual(box["summary"]["review"], 1)
        self.assertEqual(box["items"][0]["code"], "document")

    def test_after_generation(self):
        for rid in ("H-2026-031", "H-2026-018", "H-2026-042", "H-2026-007"):
            service.generate_entries(self.conn, rid, self.accountant)
        self.assertEqual(service.inbox(self.conn, self.accountant)["summary"]["data"], 0)
        self.assertEqual(service.inbox(self.conn, self.reviewer)["summary"]["review"], 5)

    def test_after_review_clear(self):
        for rid in ("H-2026-031", "H-2026-018", "H-2026-042", "H-2026-007"):
            service.generate_entries(self.conn, rid, self.accountant)
            service.review_entries(self.conn, rid, self.reviewer)
        service.review_document(self.conn, "H-2026-042", self.reviewer)
        self.assertEqual(service.inbox(self.conn, self.reviewer)["summary"]["review"], 0)


if __name__ == "__main__":
    unittest.main()
