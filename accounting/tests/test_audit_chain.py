"""审计日志哈希链测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import audit, auth, db, service  # noqa: E402


class AuditChainTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_initial_chain(self):
        result = audit.verify(self.conn)
        self.assertTrue(result["ok"])
        self.assertEqual(result["total"], 8)

    def test_append_extends_chain(self):
        service.run_test(self.conn, "H-2026-031")
        result = audit.verify(self.conn)
        self.assertTrue(result["ok"])
        self.assertEqual(result["total"], 9)

    def test_tamper_detected(self):
        row = self.conn.execute("SELECT id FROM audit_log ORDER BY rowid LIMIT 1").fetchone()
        self.conn.execute("UPDATE audit_log SET detail = '被改过了' WHERE id = ?", (row["id"],))
        self.conn.commit()

        result = audit.verify(self.conn)
        self.assertFalse(result["ok"])
        self.assertEqual(result["brokenAt"], row["id"])

    def test_rebuild_restores(self):
        self.conn.execute("UPDATE audit_log SET detail = '被改过了'")
        self.conn.commit()
        audit.rebuild_chain(self.conn)
        self.assertTrue(audit.verify(self.conn)["ok"])


if __name__ == "__main__":
    unittest.main()
