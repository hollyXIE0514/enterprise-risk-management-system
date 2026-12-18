"""合约导入测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402

HEADER = "合约号,类型,名义金额,币种,起始日,到期日,对手方,信用评级,描述"
ROW = ["FX-2027-001", "远期", "2000000", "USD", "2027-01-10", "2027-04-10", "中国银行宁波分行", "AA+", "美元远期结汇"]


def csv_text(rows):
    lines = [HEADER]
    lines.extend(",".join(str(c) for c in row) for row in rows)
    return "\n".join(lines) + "\n"


class InstrumentImportTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_parse_valid(self):
        rows = service.parse_instrument_csv(csv_text([ROW]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["kind"], "forward")
        self.assertEqual(rows[0]["rating"], "AA+")

    def test_bad_kind(self):
        bad = list(ROW)
        bad[1] = "掉期"
        with self.assertRaises(ValueError):
            service.parse_instrument_csv(csv_text([bad]))

    def test_bad_dates(self):
        bad = list(ROW)
        bad[4], bad[5] = "2027-05-01", "2027-04-01"
        with self.assertRaises(ValueError):
            service.parse_instrument_csv(csv_text([bad]))

    def test_bad_amount(self):
        bad = list(ROW)
        bad[2] = "-1"
        with self.assertRaises(ValueError):
            service.parse_instrument_csv(csv_text([bad]))

    def test_duplicate_in_file(self):
        with self.assertRaises(ValueError):
            service.parse_instrument_csv(csv_text([ROW, ROW]))

    def test_import_and_update(self):
        rows = service.parse_instrument_csv(csv_text([ROW]))
        result = service.import_instruments(self.conn, rows, self.user)
        self.assertEqual({k: result[k] for k in ("created", "updated", "total")}, {"created": 1, "updated": 0, "total": 1})
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM instrument WHERE id = 'FX-2027-001'").fetchone()[0], 1
        )

        rows2 = service.parse_instrument_csv(csv_text([ROW]))
        rows2[0]["notional"] = 2500000
        result2 = service.import_instruments(self.conn, rows2, self.user)
        self.assertEqual({k: result2[k] for k in ("created", "updated", "total")}, {"created": 0, "updated": 1, "total": 1})
        self.assertEqual(float(self.conn.execute(
            "SELECT notional FROM instrument WHERE id = 'FX-2027-001'").fetchone()[0]), 2500000.0)

    def test_list_instruments(self):
        rows = service.parse_instrument_csv(csv_text([ROW]))
        service.import_instruments(self.conn, rows, self.user)
        items = service.list_instruments(self.conn)
        self.assertTrue(any(i["ref"] == "FX-2027-001" for i in items))


if __name__ == "__main__":
    unittest.main()
