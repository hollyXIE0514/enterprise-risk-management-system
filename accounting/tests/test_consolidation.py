"""多主体合并测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, service  # noqa: E402


class ConsolidationTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_summary(self):
        data = service.consolidation(self.conn)
        self.assertEqual(data["summary"]["entities"], 2)
        self.assertEqual(data["summary"]["relations"], 5)
        self.assertEqual(data["summary"]["active"], 4)
        self.assertAlmostEqual(data["summary"]["reserve"], 588000.0, places=2)
        self.assertAlmostEqual(data["summary"]["ineffective"], -49000.0, places=2)

    def test_second_entity_included(self):
        data = service.consolidation(self.conn)
        group = next(e for e in data["entities"] if e["id"] == "E-002")
        self.assertEqual(group["relations"], 1)
        self.assertAlmostEqual(group["reserve"], 400000.0, places=2)

    def test_entities_sum_to_total(self):
        data = service.consolidation(self.conn)
        self.assertAlmostEqual(sum(e["reserve"] for e in data["entities"]), data["summary"]["reserve"], places=2)
        self.assertEqual(sum(e["relations"] for e in data["entities"]), data["summary"]["relations"])


if __name__ == "__main__":
    unittest.main()
