"""披露模板预置测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import db, service  # noqa: E402
from server.disclosure_template import seed_disclosure_template  # noqa: E402


class DisclosureTemplateTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.conn.execute("DELETE FROM disclosure_item")
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        if os.path.exists(self.path):
            os.unlink(self.path)

    def test_seed_nine_template_rows(self):
        inserted = seed_disclosure_template(self.conn)
        self.conn.commit()
        self.assertEqual(inserted, 9)
        codes = [r["code"] for r in self.conn.execute(
            "SELECT code FROM disclosure_item ORDER BY code")]
        self.assertEqual(codes, [f"D-{i:02d}" for i in range(1, 10)])
        data = service.bootstrap(self.conn)
        disclosure = data["disclosure"]
        self.assertEqual(len(disclosure), 9)
        # 系统计算值覆盖模板占位，而不是显示 0。
        self.assertAlmostEqual(disclosure[4]["value"], data["stats"]["instrumentFv"], places=2)
        self.assertAlmostEqual(disclosure[5]["value"], data["stats"]["reserve"], places=2)
        self.assertAlmostEqual(disclosure[6]["value"], data["stats"]["ineffective"], places=2)

    def test_seed_is_idempotent(self):
        self.assertEqual(seed_disclosure_template(self.conn), 9)
        self.conn.commit()
        self.assertEqual(seed_disclosure_template(self.conn), 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM disclosure_item").fetchone()[0], 9)

    def test_db_init_seeds_when_relations_exist_but_disclosure_missing(self):
        self.conn.close()
        reopened = db.init(self.path, demo=False)
        count = reopened.execute("SELECT COUNT(*) FROM disclosure_item").fetchone()[0]
        reopened.close()
        self.assertEqual(count, 9)
        self.conn = db.init(self.path)

    def test_no_relations_gets_no_template(self):
        fd, empty = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            conn = db.init(empty, demo=False)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM disclosure_item").fetchone()[0], 0)
            conn.close()
        finally:
            os.unlink(empty)


if __name__ == "__main__":
    unittest.main()
