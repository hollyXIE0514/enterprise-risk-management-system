"""估值导入与比对测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402

HEADER = "关系编号,估值日,工具公允价值变动,被套期项目现值变动,即期要素,估值来源"
ROW = "H-2026-031,2026-12-31,31000,-30000,30000,中国银行估值"


def csv_text(rows):
    return "\n".join([HEADER] + rows) + "\n"


class ValuationImportTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_parse_valid(self):
        rows = service.parse_valuation_csv(csv_text([ROW]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "中国银行估值")

    def test_missing_source(self):
        bad = "H-2026-031,2026-12-31,31000,-30000,,"
        with self.assertRaises(ValueError):
            service.parse_valuation_csv(csv_text([bad]))

    def test_unknown_relation(self):
        rows = service.parse_valuation_csv(csv_text(["H-9999-999,2026-12-31,1,-1,,测试"]))
        with self.assertRaises(ValueError):
            service.import_valuations(self.conn, rows, self.user)

    def test_import_does_not_replace_primary(self):
        rows = service.parse_valuation_csv(csv_text(["H-2026-031,2026-12-31,99999,-99999,,外部估值"]))
        result = service.import_valuations(self.conn, rows, self.user)
        self.assertEqual(result["created"], 1)

        data = service.get_relation(self.conn, "H-2026-031")
        self.assertEqual(data["valuation"]["instrumentFV"], 31000.0)
        primary = self.conn.execute(
            "SELECT COUNT(*) FROM valuation WHERE relation_id = 'H-2026-031' AND is_primary = 1"
        ).fetchone()[0]
        self.assertEqual(primary, 1)

    def test_multiple_sources_same_date(self):
        rows = service.parse_valuation_csv(csv_text([ROW, "H-2026-031,2026-12-31,31000,-30000,,彭博"]))
        result = service.import_valuations(self.conn, rows, self.user)
        self.assertEqual(result["created"], 2)
        count = self.conn.execute(
            "SELECT COUNT(*) FROM valuation WHERE relation_id = 'H-2026-031' AND is_primary = 0"
        ).fetchone()[0]
        self.assertEqual(count, 2)

    def test_reconcile_matched(self):
        rows = service.parse_valuation_csv(csv_text([ROW]))
        service.import_valuations(self.conn, rows, self.user)
        result = service.reconcile_valuations(self.conn, "2026-12")
        self.assertTrue(result["balanced"])
        self.assertEqual(result["summary"]["matched"], 1)
        self.assertEqual(result["rows"][0]["diff_fv"], 0.0)

    def test_reconcile_diff(self):
        rows = service.parse_valuation_csv(csv_text(["H-2026-031,2026-12-31,31001,-30000,,中国银行估值"]))
        service.import_valuations(self.conn, rows, self.user)
        result = service.reconcile_valuations(self.conn, "2026-12")
        self.assertFalse(result["balanced"])
        self.assertEqual(result["summary"]["diff"], 1)
        self.assertEqual(result["rows"][0]["diff_fv"], 1.0)


if __name__ == "__main__":
    unittest.main()
