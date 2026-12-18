"""凭证落库测试：版本、作废、复核、门禁。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class EntryPersistenceTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def _entries(self, relation_id):
        return self.conn.execute(
            "SELECT * FROM journal_entry WHERE relation_id = ? ORDER BY version", (relation_id,)
        ).fetchall()

    def test_generate_persists_draft(self):
        result = service.generate_entries(self.conn, "H-2026-031", self.accountant)
        self.assertEqual(result["entriesMeta"]["status"], "draft")
        self.assertEqual(result["entriesMeta"]["version"], 1)
        self.assertEqual(len(result["entries"]), 1)

        lines = self.conn.execute(
            "SELECT * FROM journal_line WHERE entry_id = ?", (result["entries"][0]["id"],)
        ).fetchall()
        self.assertEqual(len(lines), 3)
        debit = sum(float(l["debit"]) for l in lines)
        credit = sum(float(l["credit"]) for l in lines)
        self.assertAlmostEqual(debit, credit)

    def test_regenerate_supersedes_old_version(self):
        service.generate_entries(self.conn, "H-2026-031", self.accountant)
        result = service.generate_entries(self.conn, "H-2026-031", self.accountant)
        self.assertEqual(result["entriesMeta"]["version"], 2)

        rows = self._entries("H-2026-031")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["status"], "superseded")
        self.assertEqual(rows[1]["status"], "draft")
        self.assertEqual(len(result["entries"]), 1)

    def test_review_blocks_regenerate(self):
        service.generate_entries(self.conn, "H-2026-031", self.accountant)
        service.review_entries(self.conn, "H-2026-031", self.reviewer)

        result = service.get_relation(self.conn, "H-2026-031")
        self.assertEqual(result["entriesMeta"]["status"], "reviewed")

        with self.assertRaises(ValueError):
            service.generate_entries(self.conn, "H-2026-031", self.accountant)

    def test_pending_cannot_generate(self):
        created = service.create_relation(
            self.conn,
            {"exposureId": "EXP-2026-005", "type": "远期", "notional": 2400000},
            actor="陈可",
        )
        with self.assertRaises(ValueError):
            service.generate_entries(self.conn, created["id"], self.accountant)

    def test_terminated_cannot_generate(self):
        with self.assertRaises(ValueError):
            service.generate_entries(self.conn, "H-2025-096", self.accountant)

    def test_review_requires_draft(self):
        with self.assertRaises(ValueError):
            service.review_entries(self.conn, "H-2026-018", self.reviewer)

    def test_payload_reads_persisted_entries(self):
        service.generate_entries(self.conn, "H-2026-042", self.accountant)
        data = service.get_relation(self.conn, "H-2026-042")
        self.assertTrue(data["entriesMeta"]["persisted"])
        self.assertEqual(len(data["entries"]), 2)
        self.assertTrue(all(e["status"] == "draft" for e in data["entries"]))


if __name__ == "__main__":
    unittest.main()
