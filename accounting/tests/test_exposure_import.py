"""敞口批量导入测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, service  # noqa: E402

HEADER = "主体,单据号,描述,类型,风险,币种,金额,单位,标的,到期日,是否极可能"


def csv_text(rows):
    lines = [HEADER]
    lines.extend(",".join(str(c) for c in row) for row in rows)
    return "\n".join(lines) + "\n"


ROW = ["华东制造有限公司", "SO-9999", "美元销售收款", "极可能发生的预期交易", "外汇风险", "USD", "1500000", "", "USD/CNY", "2027-05-31", "是"]
ROW2 = ["华东制造有限公司", "PO-8888", "铜锭采购", "确定承诺", "商品价格风险", "CNY", "300", "吨", "电解铜", "2027-04-30", ""]


class ExposureImportTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_parse_valid(self):
        rows = service.parse_exposure_csv(csv_text([ROW, ROW2]))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["kind"], "forecast")
        self.assertEqual(rows[1]["amount"], 300)
        self.assertEqual(rows[1]["unit"], "吨")

    def test_duplicate_ref_in_file(self):
        with self.assertRaises(ValueError):
            service.parse_exposure_csv(csv_text([ROW, ROW]))

    def test_bad_type(self):
        bad = list(ROW)
        bad[3] = "随手写的类型"
        with self.assertRaises(ValueError):
            service.parse_exposure_csv(csv_text([bad]))

    def test_bad_currency(self):
        bad = list(ROW)
        bad[5] = "US"
        with self.assertRaises(ValueError):
            service.parse_exposure_csv(csv_text([bad]))

    def test_bad_date(self):
        bad = list(ROW)
        bad[9] = "2027/05/31"
        with self.assertRaises(ValueError):
            service.parse_exposure_csv(csv_text([bad]))

    def test_unknown_entity(self):
        rows = service.parse_exposure_csv(csv_text([ROW]))
        rows[0]["entity"] = "不存在的公司"
        with self.assertRaises(ValueError):
            service.import_exposures(self.conn, rows, self.user)

    def test_import_and_update(self):
        rows = service.parse_exposure_csv(csv_text([ROW]))
        result = service.import_exposures(self.conn, rows, self.user)
        self.assertEqual({k: result[k] for k in ("created", "updated", "total")}, {"created": 1, "updated": 0, "total": 1})

        count = self.conn.execute("SELECT COUNT(*) FROM exposure WHERE ref = 'SO-9999'").fetchone()[0]
        self.assertEqual(count, 1)

        rows2 = service.parse_exposure_csv(csv_text([ROW]))
        rows2[0]["amount"] = 1800000
        result2 = service.import_exposures(self.conn, rows2, self.user)
        self.assertEqual({k: result2[k] for k in ("created", "updated", "total")}, {"created": 0, "updated": 1, "total": 1})

        row = self.conn.execute("SELECT * FROM exposure WHERE ref = 'SO-9999'").fetchone()
        self.assertEqual(float(row["notional"]), 1800000.0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM exposure").fetchone()[0], 8)

    def test_unit_label(self):
        rows = service.parse_exposure_csv(csv_text([ROW2]))
        service.import_exposures(self.conn, rows, self.user)
        row = self.conn.execute("SELECT display_json FROM exposure WHERE ref = 'PO-8888'").fetchone()
        self.assertIn("300 吨", row["display_json"])


if __name__ == "__main__":
    unittest.main()
