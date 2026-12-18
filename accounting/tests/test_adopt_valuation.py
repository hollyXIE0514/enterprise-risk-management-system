"""采用外部估值测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402


class AdoptValuationTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_adopt_external_valuation(self):
        rows = service.parse_valuation_csv(
            "关系编号,估值日,工具公允价值变动,被套期项目现值变动,即期要素,估值来源\n"
            "H-2026-031,2026-12-31,31000,-30000,,中国银行估值\n"
        )
        service.import_valuations(self.conn, rows, self.user)
        rel = service.adopt_valuation(self.conn, "H-2026-031", "中国银行估值", "2026-12-31", self.user)
        self.assertEqual(rel["valuation"]["instrumentFV"], 31000.0)

        primaries = self.conn.execute(
            "SELECT COUNT(*) FROM valuation WHERE relation_id = 'H-2026-031' AND is_primary = 1"
        ).fetchone()[0]
        self.assertEqual(primaries, 1)

    def test_missing_source(self):
        with self.assertRaises(ValueError):
            service.adopt_valuation(self.conn, "H-2026-031", "不存在", "2026-12-31", self.user)


if __name__ == "__main__":
    unittest.main()
