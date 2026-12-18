"""导入预览测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import auth, db, previews  # noqa: E402

HEADER = "主体,单据号,描述,类型,风险,币种,金额,单位,标的,到期日,是否极可能"


class PreviewTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = db.init(self.path)
        self.user = auth.authenticate(self.conn, "chenke", "demo1234")

    def tearDown(self):
        self.conn.close()
        os.unlink(self.path)

    def test_exposure_preview_counts(self):
        text = HEADER + "\n华东制造有限公司,SO-PRE-1,新敞口,极可能发生的预期交易,外汇风险,USD,100000,,USD/CNY,2027-06-30,是\n"
        result = previews.preview_exposures(self.conn, text)
        self.assertEqual(result["created"], 1)
        self.assertEqual(result["updated"], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM exposure").fetchone()[0], 7)

    def test_exposure_preview_update(self):
        text = HEADER + "\n华东制造有限公司,PO-3312,欧元设备采购付款,极可能发生的预期交易,外汇风险,EUR,1,,EUR/CNY,2027-02-28,是\n"
        result = previews.preview_exposures(self.conn, text)
        self.assertEqual(result["updated"], 1)

    def test_exposure_preview_unknown_entity(self):
        text = HEADER + "\n不存在公司,SO-PRE-2,x,极可能发生的预期交易,外汇风险,USD,1,,USD/CNY,2027-06-30,是\n"
        result = previews.preview_exposures(self.conn, text)
        self.assertTrue(result["errors"])

    def test_valuation_preview_unknown_relation(self):
        text = ("关系编号,估值日,工具公允价值变动,被套期项目现值变动,即期要素,估值来源\n"
                "H-9999,2026-12-31,1,-1,,测试\n")
        result = previews.preview_valuations(self.conn, text)
        self.assertTrue(result["errors"])

    def test_gl_preview(self):
        text = ("期间,科目编码,科目名称,期初余额,本期借方,本期贷方,期末余额\n"
                "2026-12,1101,衍生工具,0,1000,0,1000\n")
        result = previews.preview_gl(self.conn, text, "2026-12")
        self.assertEqual(result["total"], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM gl_balance").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
