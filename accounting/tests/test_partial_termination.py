"""部分终止测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class PartialTerminationTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")
        service.generate_entries(self.conn, "H-2026-031", self.accountant)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_partial_release(self):
        result = service.terminate(self.conn, "H-2026-031", "release", self.reviewer,
                                   "部分失效", portion=0.5)
        self.assertEqual(result["status"], "active")
        self.assertEqual(result["valuation"]["reserve"], 15000.0)
        self.assertAlmostEqual(result["ratio"], 1.0, places=4)
        self.assertEqual(result["hedged"]["amount"], 500000.0)
        self.assertIn("500,000", result["hedged"]["amountLabel"])
        self.assertIn("500,000", result["instrument"]["notionalLabel"])

        entries = self.conn.execute(
            "SELECT COUNT(*) FROM journal_entry WHERE relation_id = 'H-2026-031' AND entry_type = 'terminate'"
        ).fetchone()[0]
        self.assertEqual(entries, 1)
        lines = self.conn.execute(
            "SELECT debit, credit FROM journal_line WHERE entry_id LIKE 'JE-H-2026-031-%T%'"
        ).fetchall()
        self.assertAlmostEqual(sum(float(l["debit"]) for l in lines),
                               sum(float(l["credit"]) for l in lines))

    def test_partial_then_full(self):
        service.terminate(self.conn, "H-2026-031", "release", self.reviewer, portion=0.5)
        result = service.terminate(self.conn, "H-2026-031", "release", self.reviewer, portion=1)
        self.assertEqual(result["status"], "terminated")
        self.assertEqual(result["valuation"]["reserve"], 0.0)

    def test_partial_retain(self):
        result = service.terminate(self.conn, "H-2026-031", "retain", self.reviewer, portion=0.25)
        self.assertEqual(result["status"], "active")
        self.assertEqual(result["valuation"]["reserve"], 30000.0)
        self.assertEqual(result["hedged"]["amount"], 750000.0)

    def test_invalid_portion(self):
        for value in (0, 1.5, -0.1):
            with self.assertRaises(ValueError):
                service.terminate(self.conn, "H-2026-031", "release", self.reviewer, portion=value)

    def test_version_bumped(self):
        result = service.terminate(self.conn, "H-2026-031", "release", self.reviewer, portion=0.5)
        self.assertEqual(result["memory"]["stats"]["version"], 2)


if __name__ == "__main__":
    unittest.main()
