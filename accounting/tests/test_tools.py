"""智能体工具契约测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, tools  # noqa: E402


class ToolTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.accountant = auth.authenticate(self.conn, "chenke", "demo1234")
        self.auditor = auth.authenticate(self.conn, "auditor", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_registry(self):
        items = tools.list_tools()
        self.assertEqual(len(items), 11)
        names = {i["name"] for i in items}
        self.assertIn("generate_entries", names)
        self.assertIn("export_audit_package", names)
        for item in items:
            self.assertIn("requiresReview", item)
            self.assertIn("idempotent", item)

    def test_read_tool(self):
        result = tools.execute(self.conn, "get_relation", {"id": "H-2026-031"}, self.auditor)
        self.assertEqual(result["tool"], "get_relation")
        self.assertEqual(result["result"]["id"], "H-2026-031")
        self.assertFalse(result["reviewRequired"])

    def test_write_tool_requires_review(self):
        result = tools.execute(self.conn, "generate_entries", {"id": "H-2026-031"}, self.accountant)
        self.assertTrue(result["reviewRequired"])
        self.assertEqual(result["result"]["entriesMeta"]["status"], "draft")

    def test_auditor_cannot_write(self):
        with self.assertRaises(PermissionError):
            tools.execute(self.conn, "run_effectiveness_test", {"id": "H-2026-031"}, self.auditor)

    def test_unknown_tool(self):
        with self.assertRaises(ValueError):
            tools.execute(self.conn, "drop_database", {}, self.accountant)

    def test_missing_argument(self):
        with self.assertRaises(ValueError):
            tools.execute(self.conn, "get_relation", {}, self.accountant)

    def test_audit_bundle(self):
        result = tools.execute(self.conn, "export_audit_package", {}, self.accountant)
        bundle = result["result"]
        self.assertEqual(set(bundle.keys()), {"meta", "relations", "disclosure", "logs"})
        self.assertEqual(len(bundle["relations"]), 5)


if __name__ == "__main__":
    unittest.main()
