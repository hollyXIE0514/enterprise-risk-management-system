"""多币种套期成本拆分测试。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, service  # noqa: E402


class HedgeCostTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        row = self.conn.execute("SELECT id, payload_json FROM hedge_relation WHERE id = 'H-2026-031'").fetchone()
        payload = json.loads(row["payload_json"])
        payload["cost_of_hedging"] = True
        self.conn.execute("UPDATE hedge_relation SET payload_json = ? WHERE id = ?",
                          (json.dumps(payload, ensure_ascii=False), row["id"]))
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_forward_points_are_split_from_spot(self):
        report = service.hedge_cost_report(self.conn)
        row = next(r for r in report["rows"] if r["relationId"] == "H-2026-031")
        self.assertEqual(row["currency"], "USD")
        self.assertAlmostEqual(row["spotComponent"], 50000.0, places=2)
        self.assertAlmostEqual(row["costOfHedging"], -19000.0, places=2)
        self.assertAlmostEqual(row["costOfHedgingCny"], -133950.0, places=2)

    def test_hedge_cost_ledger_rolls_forward(self):
        service.sync_hedge_cost_ledger(self.conn, "H-2026-031", "2026-11", 1000)
        service.sync_hedge_cost_ledger(self.conn, "H-2026-031", "2026-12", 500)
        self.conn.commit()
        rows = self.conn.execute(
            "SELECT period, opening_cents, additions_cents, closing_cents FROM hedge_cost_ledger ORDER BY period"
        ).fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["opening_cents"], 100000)
        self.assertEqual(rows[1]["closing_cents"], 150000)

    def test_hedge_cost_reclassification(self):
        service.sync_hedge_cost_ledger(self.conn, "H-2026-031", "2026-12", 21000)
        self.conn.commit()
        service.reclassify_hedge_cost(self.conn, "H-2026-031", 5000, "pl", {"name": "陈可"})
        row = self.conn.execute(
            "SELECT closing_cents FROM hedge_cost_ledger WHERE relation_id = 'H-2026-031'"
        ).fetchone()
        self.assertEqual(row["closing_cents"], 1600000)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM journal_entry WHERE relation_id = 'H-2026-031' AND entry_type = 'reclass'"
        ).fetchone()[0], 1)

    def test_generate_entries_updates_cost_ledger(self):
        self.conn.execute("UPDATE valuation SET spot_component = 10000 WHERE relation_id = 'H-2026-031'")
        self.conn.commit()
        service.generate_entries(self.conn, "H-2026-031", {"name": "陈可", "role": "admin"})
        report = service.hedge_cost_ledger_report(self.conn)
        row = next(r for r in report["rows"] if r["relationId"] == "H-2026-031")
        self.assertTrue(row["persisted"])
        self.assertAlmostEqual(row["closing"], 21000.0, places=2)

    def test_valuation_spot_component_wins(self):
        self.conn.execute(
            "UPDATE valuation SET spot_component = 10000 WHERE relation_id = 'H-2026-031'"
        )
        self.conn.commit()
        report = service.hedge_cost_report(self.conn)
        row = next(r for r in report["rows"] if r["relationId"] == "H-2026-031")
        self.assertEqual(row["source"], "估值快照")
        self.assertAlmostEqual(row["costOfHedging"], 21000.0, places=2)


if __name__ == "__main__":
    unittest.main()
