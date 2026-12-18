"""境外经营净投资套期测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class NetInvestmentTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")
        self.rel = service.create_net_investment(
            self.conn,
            {"name": "境外子公司净投资套期", "notional": 1000000, "currency": "USD",
             "contractRate": "7.0000", "inceptionSpot": "7.0000"},
            self.accountant,
        )

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def _set_valuation(self):
        self.conn.execute(
            "UPDATE valuation SET instrument_fv = 50000, hedged_pv = -40000 WHERE relation_id = ?",
            (self.rel["id"],),
        )
        self.conn.commit()
        service.run_test(self.conn, self.rel["id"])

    def test_create(self):
        self.assertEqual(self.rel["type"], "net_investment")
        self.assertEqual(self.rel["status"], "active")
        self.assertEqual(self.rel["docStatus"], "待复核")
        self.assertAlmostEqual(self.rel["ratio"], 1.0, places=4)

    def test_generate_uses_translation_reserve(self):
        self._set_valuation()
        result = service.generate_entries(self.conn, self.rel["id"], self.accountant)
        accounts = [line["account"] for e in result["entries"] for line in e["lines"]]
        self.assertIn("其他综合收益——外币报表折算差额", accounts)
        self.assertEqual(result["valuation"]["reserve"], 40000.0)

    def test_partial_disposal(self):
        self._set_valuation()
        service.generate_entries(self.conn, self.rel["id"], self.accountant)
        result = service.dispose_net_investment(self.conn, self.rel["id"], 0.5, self.reviewer, "出售一半股权")
        self.assertEqual(result["status"], "active")
        self.assertEqual(result["valuation"]["reserve"], 20000.0)
        self.assertEqual(result["hedged"]["amount"], 500000.0)
        self.assertIn("500,000", result["hedged"]["amountLabel"])

        entries = self.conn.execute(
            "SELECT COUNT(*) FROM journal_entry WHERE relation_id = ? AND entry_type = 'disposal'",
            (self.rel["id"],),
        ).fetchone()[0]
        self.assertEqual(entries, 1)

    def test_full_disposal_terminates(self):
        self._set_valuation()
        service.generate_entries(self.conn, self.rel["id"], self.accountant)
        result = service.dispose_net_investment(self.conn, self.rel["id"], 1, self.reviewer, "全部处置")
        self.assertEqual(result["status"], "terminated")
        self.assertEqual(result["valuation"]["reserve"], 0.0)

    def test_invalid_portion(self):
        with self.assertRaises(ValueError):
            service.dispose_net_investment(self.conn, self.rel["id"], 1.5, self.reviewer)
        with self.assertRaises(ValueError):
            service.dispose_net_investment(self.conn, self.rel["id"], 0, self.reviewer)

    def test_non_net_investment_rejected(self):
        with self.assertRaises(ValueError):
            service.dispose_net_investment(self.conn, "H-2026-031", 0.5, self.reviewer)


if __name__ == "__main__":
    unittest.main()
