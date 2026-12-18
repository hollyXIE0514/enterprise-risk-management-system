"""服务层与存储层的集成测试，不需要启动 HTTP。

运行：
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, service  # noqa: E402


class ServerTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_bootstrap_shape(self):
        data = service.bootstrap(self.conn)
        self.assertEqual(len(data["relations"]), 5)
        self.assertEqual(len(data["exposures"]), 7)
        self.assertEqual(len(data["disclosure"]), 9)
        self.assertEqual(data["stats"]["reserve"], 588000.0)
        self.assertEqual(data["stats"]["ineffective"], -49000.0)

    def test_derived_status(self):
        data = service.bootstrap(self.conn)
        status = {r["id"]: r["status"] for r in data["relations"]}
        self.assertEqual(status["H-2026-007"], "warning")
        self.assertEqual(status["H-2025-096"], "terminated")

    def test_report_balanced(self):
        report = service.report(self.conn, "H-2026-042")
        self.assertTrue(report["checks"]["balanced"])
        self.assertEqual(report["measurement"]["ineffective_pnl"], "-70000.00")
        self.assertEqual(report["checks"]["entry_count"], 2)

    def test_run_test_persists(self):
        before = len(service.get_relation(self.conn, "H-2026-031")["tests"])
        updated = service.run_test(self.conn, "H-2026-031")
        self.assertEqual(len(updated["tests"]), before + 1)
        self.assertEqual(updated["tests"][0]["date"], "2026-12-31")
        self.assertIn(updated["tests"][0]["conclusion"], ("有效", "需再平衡"))

    def test_create_relation(self):
        created = service.create_relation(
            self.conn,
            {"exposureId": "EXP-2026-005", "type": "远期", "notional": 1200000, "rate": "7.0850"},
        )
        self.assertTrue(created["id"].startswith("H-2026-"))
        self.assertAlmostEqual(created["ratio"], 0.5, places=4)
        self.assertEqual(created["docStatus"], "待复核")

        data = service.bootstrap(self.conn)
        self.assertEqual(len(data["relations"]), 6)
        exposure = next(e for e in data["exposures"] if e["id"] == "EXP-2026-005")
        self.assertEqual(exposure["status"], "部分套保")

    def test_audit_grows(self):
        before = len(service.audit_log(self.conn))
        service.run_test(self.conn, "H-2026-018")
        self.assertEqual(len(service.audit_log(self.conn)), before + 1)


if __name__ == "__main__":
    unittest.main()
