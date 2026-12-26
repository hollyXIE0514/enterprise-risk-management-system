"""主体层级测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, service  # noqa: E402


class EntityHierarchyTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_set_parent_and_hierarchy_level(self):
        admin = {"name": "管理员", "role": "admin"}
        service.set_entity_parent(self.conn, "E-001", "E-002", admin)
        data = service.entity_hierarchy(self.conn)
        rows = {r["id"]: r for r in data["rows"]}
        self.assertEqual(rows["E-001"]["parentId"], "E-002")
        self.assertEqual(rows["E-001"]["level"], 1)
        self.assertEqual(data["roots"], ["E-002"])

    def test_parent_cycle_rejected(self):
        admin = {"name": "管理员", "role": "admin"}
        service.set_entity_parent(self.conn, "E-001", "E-002", admin)
        with self.assertRaises(ValueError):
            service.set_entity_parent(self.conn, "E-002", "E-001", admin)


if __name__ == "__main__":
    unittest.main()
