"""数字血缘与审计包测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, seed_scenario, service  # noqa: E402


class LineageTests(unittest.TestCase):
    def test_lineage_contains_relation_audit_and_package_hash(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            conn = db.init(path, demo=False, admin_password="demo1234")
            try:
                seed_scenario.apply(conn)
                rid = conn.execute("SELECT id FROM hedge_relation LIMIT 1").fetchone()[0]
                data = service.relation_lineage(conn, rid)
                self.assertEqual(data["relationId"], rid)
                self.assertTrue(data["packageHash"])
                self.assertTrue(data["auditIntegrity"]["ok"])
                self.assertGreater(len(data["audit"]), 0)
                self.assertIsNotNone(data["relation"]["valuation"])
                self.assertIn("upstreamBundles", data)
            finally:
                conn.close()
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
