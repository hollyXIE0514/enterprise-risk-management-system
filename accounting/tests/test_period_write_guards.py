"""R2-03: closed periods must reject every valuation/test write path."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402

ACTIVE = ["H-2026-031", "H-2026-018", "H-2026-042", "H-2026-007"]
ADMIN = {"username": "admin", "name": "管理员", "role": "admin"}


class PeriodWriteGuardTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")
        service.review_document(self.conn, "H-2026-042", self.reviewer)
        for rid in ACTIVE:
            service.generate_entries(self.conn, rid, self.accountant)
            service.review_entries(self.conn, rid, self.reviewer)
        service.close_period(self.conn, self.reviewer)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def _valuation(self, relation_id="H-2026-042"):
        return tuple(self.conn.execute(
            "SELECT as_of, instrument_fv, hedged_pv FROM valuation WHERE relation_id = ? AND is_primary = 1",
            (relation_id,),
        ).fetchone())

    def test_closed_period_rejects_revalue_and_direct_test(self):
        before_val = self._valuation()
        tests_before = self.conn.execute("SELECT COUNT(*) FROM effectiveness_test").fetchone()[0]
        entries_before = self.conn.execute("SELECT COUNT(*) FROM journal_entry").fetchone()[0]
        with self.assertRaises(ValueError) as ctx:
            service.revalue(self.conn, "H-2026-042", self.accountant)
        self.assertIn("已关账", str(ctx.exception))
        with self.assertRaises(ValueError) as ctx:
            service.run_test(self.conn, "H-2026-042", actor=self.accountant["name"])
        self.assertIn("已关账", str(ctx.exception))
        self.assertEqual(self._valuation(), before_val)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM effectiveness_test").fetchone()[0], tests_before)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM journal_entry").fetchone()[0], entries_before)

    def test_reopen_allows_the_same_operations_again(self):
        service.reopen_period(self.conn, self.reviewer, "R2-03 重开后复测")
        service.revalue(self.conn, "H-2026-042", self.accountant)
        before = self.conn.execute("SELECT COUNT(*) FROM effectiveness_test").fetchone()[0]
        service.run_test(self.conn, "H-2026-042", actor=self.accountant["name"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM effectiveness_test").fetchone()[0], before + 1)

    def test_bulk_valuation_imports_and_adoption_are_blocked_when_closed(self):
        before = self._valuation()
        with self.assertRaises(ValueError) as ctx:
            service.import_valuations(self.conn, [{
                "relation_id": "H-2026-042", "as_of": date(2026, 12, 15),
                "instrument_fv": Decimal("1"), "hedged_pv": Decimal("1"),
                "spot": None, "source": "R2-03-test",
            }], self.accountant)
        self.assertIn("已关账", str(ctx.exception))
        self.assertEqual(self._valuation(), before)
        # A pre-existing non-primary valuation must not be promoted after close.
        self.conn.execute(
            """INSERT INTO valuation (id, relation_id, as_of, instrument_fv, hedged_pv, source, is_primary)
               VALUES ('V-R203', 'H-2026-042', '2026-12-15', 1, 1, 'R2-03-import', 0)"""
        )
        self.conn.commit()
        with self.assertRaises(ValueError) as ctx:
            service.adopt_valuation(self.conn, "H-2026-042", "R2-03-import", "2026-12-15", self.accountant)
        self.assertIn("已关账", str(ctx.exception))
        self.assertEqual(self._valuation(), before)

    def test_revalue_cannot_move_from_locked_month_to_open_month(self):
        # Re-open a January window, but December remains locked; old valuation is December.
        self.conn.execute("UPDATE market_data SET as_of = '2027-01-15'")
        self.conn.commit()
        service.set_reporting_period(self.conn, {
            "periodStart": "2027-01-01", "periodEnd": "2027-01-31",
        }, ADMIN)
        before = self._valuation()
        with self.assertRaises(ValueError) as ctx:
            service.revalue(self.conn, "H-2026-042", self.accountant)
        self.assertIn("2026-12", str(ctx.exception))
        self.assertEqual(self._valuation(), before)

    def test_revalue_cannot_move_from_open_month_into_locked_month(self):
        # Existing Jan valuation is open; market snapshot still points to locked December.
        self.conn.execute("UPDATE valuation SET as_of = '2027-01-15' WHERE relation_id = 'H-2026-042' AND is_primary = 1")
        self.conn.commit()
        service.set_reporting_period(self.conn, {
            "periodStart": "2026-12-01", "periodEnd": "2027-01-31",
        }, ADMIN)
        before = self._valuation()
        with self.assertRaises(ValueError) as ctx:
            service.revalue(self.conn, "H-2026-042", self.accountant)
        self.assertIn("2026-12", str(ctx.exception))
        self.assertEqual(self._valuation(), before)


if __name__ == "__main__":
    unittest.main()
