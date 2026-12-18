"""关系记忆测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, documents, service  # noqa: E402


class MemoryTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.reviewer = auth.authenticate(self.conn, "wangmin", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_initial_memory(self):
        memory = service.relation_memory(self.conn, "H-2026-031")
        self.assertEqual(memory["stats"]["version"], 1)
        self.assertGreaterEqual(memory["stats"]["tests"], 2)
        self.assertTrue(memory["events"])

    def test_memory_tracks_rebalance(self):
        service.rebalance(self.conn, "H-2026-007", "instrument", 800000, self.reviewer)
        memory = service.relation_memory(self.conn, "H-2026-007")
        self.assertEqual(memory["stats"]["version"], 2)
        self.assertIn("套期再平衡", [e["action"] for e in memory["events"]])

    def test_memo_has_history(self):
        doc = documents.build_memo(self.conn, "H-2026-031")
        titles = [s["title"] for s in doc["json"]["sections"]]
        self.assertIn("五、历史判断", titles)
        self.assertTrue(doc["validation"]["passed"])


if __name__ == "__main__":
    unittest.main()
