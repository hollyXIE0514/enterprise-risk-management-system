"""运行指标测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, metrics  # noqa: E402


class MetricsTests(unittest.TestCase):
    def setUp(self):
        metrics.reset()
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)
        metrics.reset()

    def test_route_normalization(self):
        self.assertEqual(metrics.route_of("/api/relations/H-2026-031"), "/api/relations/{id}")
        self.assertEqual(metrics.route_of("/api/tools/get_relation"), "/api/tools/{id}")
        self.assertEqual(metrics.route_of("/api/bootstrap"), "/api/bootstrap")

    def test_record_and_snapshot(self):
        metrics.record("/api/bootstrap", 200, 0.01)
        metrics.record("/api/relations/H-2026-031", 200, 0.02)
        metrics.record("/api/relations/H-2026-042", 500, 0.03)

        snap = metrics.snapshot()
        self.assertEqual(snap["requests"], 3)
        self.assertEqual(snap["errors"], 1)
        self.assertAlmostEqual(snap["errorRate"], 0.3333, places=4)
        relation_route = next(r for r in snap["routes"] if r["route"] == "/api/relations/{id}")
        self.assertEqual(relation_route["count"], 2)
        self.assertEqual(relation_route["errors"], 1)

    def test_business_counts(self):
        counts = metrics.business_counts(self.conn)
        self.assertEqual(counts["relations"], 5)
        self.assertEqual(counts["activeRelations"], 4)
        self.assertEqual(counts["alerts"], 4)
        self.assertEqual(counts["users"], 4)


if __name__ == "__main__":
    unittest.main()
