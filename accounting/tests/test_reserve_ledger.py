"""储备台账测试：期初承接、重算重写、结转、勾稽。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class ReserveLedgerTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def _ledger(self, relation_id, period="2026-12"):
        return self.conn.execute(
            "SELECT * FROM reserve_ledger WHERE relation_id = ? AND period = ?", (relation_id, period)
        ).fetchone()

    def test_generate_writes_ledger(self):
        service.generate_entries(self.conn, "H-2026-031", self.user)
        row = self._ledger("H-2026-031")
        self.assertIsNotNone(row)
        self.assertEqual(row["opening_cents"], 0)
        self.assertEqual(row["additions_cents"], 3_000_000)
        self.assertEqual(row["closing_cents"], 3_000_000)

        data = service.get_relation(self.conn, "H-2026-031")
        self.assertEqual(data["valuation"]["reserve"], 30000.0)
        self.assertEqual(data["reserveRoll"]["closing"], 30000.0)

    def test_regenerate_rewrites_same_period(self):
        service.generate_entries(self.conn, "H-2026-031", self.user)
        service.generate_entries(self.conn, "H-2026-031", self.user)
        rows = self.conn.execute(
            "SELECT * FROM reserve_ledger WHERE relation_id = ?", ("H-2026-031",)
        ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["closing_cents"], 3_000_000)

    def test_opening_carries_prior_period(self):
        self.conn.execute(
            """INSERT INTO reserve_ledger
               (id, relation_id, period, opening_cents, additions_cents, reclassified_cents, closing_cents)
               VALUES ('RL-PRIOR', 'H-2026-031', '2026-11', 0, 500000, 0, 500000)"""
        )
        self.conn.commit()
        service.generate_entries(self.conn, "H-2026-031", self.user)
        row = self._ledger("H-2026-031")
        self.assertEqual(row["opening_cents"], 500_000)
        self.assertEqual(row["closing_cents"], 3_500_000)

    def test_reclassify_updates_ledger(self):
        service.generate_entries(self.conn, "H-2026-031", self.user)
        result = service.reclassify_reserve(self.conn, "H-2026-031", 10000, "pl", self.user)
        self.assertEqual(result["valuation"]["reserve"], 20000.0)
        self.assertEqual(result["reserveRoll"]["reclassified"], 10000.0)
        self.assertEqual(result["reserveRoll"]["closing"], 20000.0)

        entries = self.conn.execute(
            "SELECT * FROM journal_entry WHERE relation_id = ? AND entry_type = 'reclass'",
            ("H-2026-031",),
        ).fetchall()
        self.assertEqual(len(entries), 1)
        lines = self.conn.execute(
            "SELECT * FROM journal_line WHERE entry_id = ?", (entries[0]["id"],)
        ).fetchall()
        debit = sum(float(l["debit"]) for l in lines)
        credit = sum(float(l["credit"]) for l in lines)
        self.assertAlmostEqual(debit, credit)

    def test_reclassify_inventory_targets_stock(self):
        service.generate_entries(self.conn, "H-2026-031", self.user)
        service.reclassify_reserve(self.conn, "H-2026-031", 5000, "inventory", self.user)
        row = self.conn.execute(
            "SELECT account_name FROM journal_line WHERE account_name LIKE '%存货%' LIMIT 1"
        ).fetchone()
        self.assertIsNotNone(row)

    def test_reclassify_over_balance_rejected(self):
        service.generate_entries(self.conn, "H-2026-031", self.user)
        with self.assertRaises(ValueError):
            service.reclassify_reserve(self.conn, "H-2026-031", 40000, "pl", self.user)

    def test_reclassify_negative_debit_reserve(self):
        self.conn.execute(
            "UPDATE valuation SET instrument_fv = -50000, hedged_pv = 30000 "
            "WHERE relation_id = 'H-2026-031' AND is_primary = 1"
        )
        self.conn.commit()
        service.generate_entries(self.conn, "H-2026-031", self.user)
        self.assertEqual(service.get_relation(self.conn, "H-2026-031")["valuation"]["reserve"], -30000.0)

        result = service.reclassify_reserve(self.conn, "H-2026-031", 10000, "pl", self.user)
        self.assertEqual(result["valuation"]["reserve"], -20000.0)
        self.assertEqual(result["reserveRoll"]["reclassified"], -10000.0)
        self.assertEqual(result["reserveRoll"]["closing"], -20000.0)
        entry = self.conn.execute(
            "SELECT * FROM journal_entry WHERE relation_id = ? AND entry_type = 'reclass'",
            ("H-2026-031",),
        ).fetchone()
        self.assertIsNotNone(entry)
        lines = self.conn.execute("SELECT * FROM journal_line WHERE entry_id = ?", (entry["id"],)).fetchall()
        self.assertAlmostEqual(sum(float(x["debit"]) for x in lines), sum(float(x["credit"]) for x in lines))
        oci = [x for x in lines if "其他综合收益" in x["account_name"]]
        self.assertEqual(len(oci), 1)
        self.assertGreater(float(oci[0]["credit"]), 0)

    def test_reclassify_negative_reserve_over_absolute_balance_rejected(self):
        self.conn.execute(
            "UPDATE valuation SET instrument_fv = -50000, hedged_pv = 30000 "
            "WHERE relation_id = 'H-2026-031' AND is_primary = 1"
        )
        self.conn.commit()
        service.generate_entries(self.conn, "H-2026-031", self.user)
        with self.assertRaises(ValueError):
            service.reclassify_reserve(self.conn, "H-2026-031", 30001, "pl", self.user)

    def test_fair_value_has_no_ledger(self):
        service.generate_entries(self.conn, "H-2026-042", self.user)
        self.assertIsNone(self._ledger("H-2026-042"))
        data = service.get_relation(self.conn, "H-2026-042")
        self.assertEqual(data["valuation"]["reserve"], 0.0)

    def test_ledger_equation(self):
        service.generate_entries(self.conn, "H-2026-018", self.user)
        row = self._ledger("H-2026-018")
        self.assertEqual(
            row["closing_cents"],
            row["opening_cents"] + row["additions_cents"] - row["reclassified_cents"],
        )


if __name__ == "__main__":
    unittest.main()
