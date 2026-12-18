"""再平衡与终止测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class RebalanceTerminateTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def _approvals(self, relation_id):
        return self.conn.execute(
            "SELECT COUNT(*) FROM approval WHERE object_id = ?", (relation_id,)
        ).fetchone()[0]

    def test_rebalance_instrument(self):
        before = self._approvals("H-2026-007")
        result = service.rebalance(self.conn, "H-2026-007", "instrument", 800000, self.reviewer, "补足缺口")
        self.assertAlmostEqual(result["ratio"], 1.0, places=4)
        self.assertEqual(result["instrument"]["notional"], 800000.0)
        self.assertEqual(result["status"], "active")
        self.assertEqual(result["docStatus"], "待复核")
        self.assertEqual(self._approvals("H-2026-007"), before + 1)

    def test_rebalance_hedged(self):
        result = service.rebalance(self.conn, "H-2026-007", "hedged", 600000, self.reviewer)
        self.assertAlmostEqual(result["ratio"], 1.0, places=4)
        self.assertEqual(result["hedged"]["amount"], 600000.0)

    def test_rebalance_invalid(self):
        with self.assertRaises(ValueError):
            service.rebalance(self.conn, "H-2026-007", "both", 800000, self.reviewer)
        with self.assertRaises(ValueError):
            service.rebalance(self.conn, "H-2026-007", "instrument", 0, self.reviewer)

    def test_rebalance_after_close_rejected(self):
        self.conn.execute(
            "INSERT INTO period_close (period, status, closed_by, closed_at) VALUES ('2026-12', 'closed', 'wangmin', '2026-12-31')"
        )
        self.conn.commit()
        with self.assertRaises(ValueError):
            service.rebalance(self.conn, "H-2026-007", "instrument", 800000, self.reviewer)

    def test_terminate_retain_keeps_reserve(self):
        service.generate_entries(self.conn, "H-2026-007", self.accountant)
        result = service.terminate(self.conn, "H-2026-007", "retain", self.reviewer, "改为内部对冲")
        self.assertEqual(result["status"], "terminated")
        self.assertEqual(result["valuation"]["reserve"], 158000.0)

        row = self.conn.execute(
            "SELECT COUNT(*) FROM journal_entry WHERE relation_id = 'H-2026-007' AND entry_type = 'terminate'"
        ).fetchone()[0]
        self.assertEqual(row, 0)

    def test_terminate_release_moves_reserve(self):
        service.generate_entries(self.conn, "H-2026-007", self.accountant)
        result = service.terminate(self.conn, "H-2026-007", "release", self.reviewer, "预期交易取消")
        self.assertEqual(result["status"], "terminated")
        self.assertEqual(result["valuation"]["reserve"], 0.0)

        entries = self.conn.execute(
            "SELECT * FROM journal_entry WHERE relation_id = 'H-2026-007' AND entry_type = 'terminate'"
        ).fetchall()
        self.assertEqual(len(entries), 1)
        lines = self.conn.execute(
            "SELECT * FROM journal_line WHERE entry_id = ?", (entries[0]["id"],)
        ).fetchall()
        debit = sum(float(l["debit"]) for l in lines)
        credit = sum(float(l["credit"]) for l in lines)
        self.assertAlmostEqual(debit, credit)

    def test_terminate_twice_rejected(self):
        service.terminate(self.conn, "H-2026-007", "retain", self.reviewer)
        with self.assertRaises(ValueError):
            service.terminate(self.conn, "H-2026-007", "retain", self.reviewer)

    def test_invalid_treatment(self):
        with self.assertRaises(ValueError):
            service.terminate(self.conn, "H-2026-007", "whatever", self.reviewer)


if __name__ == "__main__":
    unittest.main()
