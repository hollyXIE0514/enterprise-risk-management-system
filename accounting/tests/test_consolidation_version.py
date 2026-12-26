"""合并报表版本留痕测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class ConsolidationVersionTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_versions_are_incremental_and_immutable(self):
        first = service.save_consolidation_report(self.conn, self.user, "月末初版")
        second = service.save_consolidation_report(self.conn, self.user, "调整后")
        self.assertEqual(first["version"], 1)
        self.assertEqual(second["version"], 2)
        self.assertNotEqual(first["id"], second["id"])
        reports = service.consolidation_reports(self.conn)
        self.assertEqual([r["version"] for r in reports], [2, 1])
        snapshot = service.get_consolidation_report(self.conn, first["id"])
        self.assertEqual(snapshot["version"], 1)
        self.assertIn("consolidation", snapshot)
        self.assertIn("snapshotHash", snapshot)


    def test_compare_versions(self):
        first = service.save_consolidation_report(self.conn, self.user, "初版")
        service.add_elimination(self.conn, {
            "fromEntityId": "E-001", "toEntityId": "E-002", "effect": "reserve", "amount": 10000,
        }, self.user)
        second = service.save_consolidation_report(self.conn, self.user, "抵销后")
        result = service.compare_consolidation_reports(self.conn, first["id"], second["id"])
        net = next(m for m in result["metrics"] if m["key"] == "netReserve")
        self.assertAlmostEqual(net["delta"], -10000.0, places=2)
        self.assertTrue(result["eliminations"]["added"])
        self.assertTrue(result["entities"])


if __name__ == "__main__":
    unittest.main()
