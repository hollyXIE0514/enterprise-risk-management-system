"""公允价值套期摊销测试。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402

PAYLOAD = {
    "id": "H-TEST-001",
    "name": "固定利率贷款公允价值套期",
    "entity": "华东制造有限公司",
    "type": "fair_value",
    "hedged": {
        "ref": "LOAN-T", "description": "固定利率贷款", "kind": "asset",
        "notional": 1000000, "currency": "CNY", "maturity": "2026-12-31",
        "risk": "interest_rate", "account": "贷款",
    },
    "instrument": {
        "ref": "IRS-T", "description": "利率互换", "kind": "swap",
        "notional": 1000000, "currency": "CNY", "start": "2026-01-01",
        "end": "2026-12-31", "counterparty": "测试银行", "credit_rating": "AA",
        "terms": {"amort_rate": "0.05", "amort_months": "12"},
    },
    "ratio": 1.0,
    "designated_on": "2026-01-01",
    "method": "美元抵销法",
}


class AmortizationTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")
        self._insert_relation()

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def _insert_relation(self):
        c = self.conn
        c.execute(
            """INSERT INTO instrument
               (id, ref, kind, notional, currency, start_date, end_date, counterparty,
                credit_rating, is_derivative, is_written_option, description)
               VALUES ('IRS-T', 'IRS-T', 'swap', 1000000, 'CNY', '2026-01-01', '2026-12-31',
                       '测试银行', 'AA', 1, 0, '利率互换')"""
        )
        c.execute(
            """INSERT INTO hedge_relation
               (id, name, entity_id, type, status, instrument_id, ratio, designated_on, method,
                risk, pair, objective, strategy, ineffective_reason, ratio_basis,
                payload_json, display_json, doc_complete, doc_status, version)
               VALUES ('H-TEST-001', '固定利率贷款公允价值套期', 'E-001', 'fair_value', 'active',
                       'IRS-T', 1.0, '2026-01-01', '美元抵销法', 'interest_rate', '固定利率',
                       '', '', '', '', ?, ?, 1, 'reviewed', 1)""",
            (json.dumps(PAYLOAD, ensure_ascii=False),
             json.dumps({"amountLabel": "CNY 1,000,000", "notionalLabel": "CNY 1,000,000",
                         "rate": "固定 5%", "instrumentKindLabel": "互换", "creditRating": "AA"},
                        ensure_ascii=False)),
        )
        c.execute(
            """INSERT INTO valuation
               (id, relation_id, as_of, instrument_fv, hedged_pv, source, is_primary)
               VALUES ('V-TEST', 'H-TEST-001', '2026-12-31', 50000, -60000, '系统快照', 1)"""
        )
        c.commit()

    def test_build_schedule(self):
        rows = service.build_amortization(self.conn, "H-TEST-001", self.user)
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[0]["opening"], -60000.0)
        self.assertEqual(rows[-1]["closing"], 0.0)
        self.assertTrue(all(r["amortization"] < 0 for r in rows))

    def test_generate_books_amortization(self):
        service.build_amortization(self.conn, "H-TEST-001", self.user)
        service.run_test(self.conn, "H-TEST-001")
        result = service.generate_entries(self.conn, "H-TEST-001", self.user)
        self.assertEqual(len(result["entries"]), 3)
        self.assertTrue(any(e["summary"] == "摊销被套期项目账面调整" for e in result["entries"]))

        row = self.conn.execute(
            "SELECT booked FROM amortization_schedule WHERE relation_id = 'H-TEST-001' AND period = '2026-12'"
        ).fetchone()
        self.assertEqual(row["booked"], 1)

    def test_regenerate_does_not_duplicate_amortization(self):
        service.build_amortization(self.conn, "H-TEST-001", self.user)
        service.run_test(self.conn, "H-TEST-001")
        service.generate_entries(self.conn, "H-TEST-001", self.user)
        service.generate_entries(self.conn, "H-TEST-001", self.user)
        count = self.conn.execute(
            "SELECT COUNT(*) FROM journal_entry WHERE relation_id = 'H-TEST-001' AND entry_type = 'amortization'"
        ).fetchone()[0]
        self.assertEqual(count, 1)

    def test_rebuild_blocked_after_booking(self):
        service.build_amortization(self.conn, "H-TEST-001", self.user)
        service.run_test(self.conn, "H-TEST-001")
        service.generate_entries(self.conn, "H-TEST-001", self.user)
        with self.assertRaises(ValueError):
            service.build_amortization(self.conn, "H-TEST-001", self.user)

    def test_manual_parameters(self):
        rows = service.build_amortization(self.conn, "H-TEST-001", self.user, rate=0.06, months=6)
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[-1]["closing"], 0.0)

    def test_invalid_rate(self):
        with self.assertRaises(ValueError):
            service.build_amortization(self.conn, "H-TEST-001", self.user, rate=5, months=12)

    def test_invalid_months(self):
        with self.assertRaises(ValueError):
            service.build_amortization(self.conn, "H-TEST-001", self.user, rate=0.05, months=0)

    def test_inventory_rejected(self):
        with self.assertRaises(ValueError):
            service.build_amortization(self.conn, "H-2026-042", self.user, rate=0.05, months=12)

    def test_non_fair_value_rejected(self):
        with self.assertRaises(ValueError):
            service.build_amortization(self.conn, "H-2026-031", self.user)


if __name__ == "__main__":
    unittest.main()
