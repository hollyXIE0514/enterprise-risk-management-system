"""完整演示数据测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, seed_full  # noqa: E402


class SeedFullTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_adds_net_investment_and_attachments(self):
        summary = seed_full.apply(self.conn)
        self.assertIsNotNone(summary["relation"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM hedge_relation").fetchone()[0], 6)

        row = self.conn.execute(
            "SELECT * FROM hedge_relation WHERE type = 'net_investment'"
        ).fetchone()
        self.assertIsNotNone(row)
        valuation = self.conn.execute(
            "SELECT instrument_fv FROM valuation WHERE relation_id = ? AND is_primary = 1", (row["id"],)
        ).fetchone()
        self.assertEqual(float(valuation["instrument_fv"]), 35000.0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM attachment").fetchone()[0], 3)

    def test_idempotent(self):
        seed_full.apply(self.conn)
        summary = seed_full.apply(self.conn)
        self.assertIsNone(summary["relation"])
        self.assertEqual(summary["attachments"], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM hedge_relation").fetchone()[0], 6)


if __name__ == "__main__":
    unittest.main()
