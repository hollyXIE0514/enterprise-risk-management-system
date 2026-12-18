"""准则版本化测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class RulePackTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_pack_listed(self):
        packs = service.list_rule_packs(self.conn)
        self.assertEqual(len(packs), 1)
        self.assertEqual(packs[0]["id"], "CAS24-2017")
        self.assertEqual(packs[0]["relations"], 5)

    def test_relation_bound(self):
        data = service.get_relation(self.conn, "H-2026-031")
        self.assertEqual(data["rulePack"], "CAS24-2017")

    def test_new_relation_uses_current(self):
        rel = service.create_relation(self.conn, {
            "name": "新准则关系", "type": "cash_flow", "exposureId": "EXP-2026-001",
            "instrumentRef": "NEW-IRS", "instrumentKind": "forward",
            "instrumentNotional": 500000, "start": "2026-12-01", "end": "2027-01-31",
            "counterparty": "中国银行", "creditRating": "AA+", "ratio": 0.5,
            "contractRate": "7.0500", "inceptionSpot": "7.0000",
        }, "陈可")
        self.assertEqual(rel["rulePack"], "CAS24-2017")
        self.assertEqual(service.list_rule_packs(self.conn)[0]["relations"], 6)


if __name__ == "__main__":
    unittest.main()
