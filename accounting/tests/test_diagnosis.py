"""异常归因测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service, tools  # noqa: E402


class DiagnosisTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def _codes(self, relation_id):
        return {c["code"] for c in service.diagnose_relation(self.conn, relation_id)["causes"]}

    def test_ratio_and_expiry(self):
        codes = self._codes("H-2026-007")
        self.assertIn("ratio", codes)
        self.assertIn("offset", codes)
        self.assertIn("expired", codes)

    def test_ineffective_and_document(self):
        codes = self._codes("H-2026-042")
        self.assertIn("ineffective", codes)
        self.assertIn("document", codes)

    def test_healthy_relation(self):
        result = service.diagnose_relation(self.conn, "H-2026-031")
        self.assertEqual(result["causes"], [])
        self.assertEqual(result["summary"]["total"], 0)

    def test_market_stale(self):
        self.conn.execute("UPDATE market_data SET as_of = '2026-11-30'")
        self.conn.commit()
        codes = self._codes("H-2026-031")
        self.assertIn("market", codes)

    def test_tool_registered(self):
        names = {t["name"] for t in tools.list_tools()}
        self.assertIn("diagnose_relation", names)
        result = tools.execute(self.conn, "diagnose_relation", {"id": "H-2026-042"}, self.user)
        self.assertEqual(result["result"]["relationId"], "H-2026-042")


if __name__ == "__main__":
    unittest.main()
