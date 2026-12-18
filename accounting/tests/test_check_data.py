"""导入前预检测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_data  # noqa: E402
from server import db  # noqa: E402

EXPOSURE = (
    "主体,单据号,描述,类型,风险,币种,金额,单位,标的,到期日,是否极可能\n"
    "华东制造有限公司,SO-CHK-1,美元销售,极可能发生的预期交易,外汇风险,USD,100000,,USD/CNY,2027-06-30,是\n"
)
INSTRUMENT = (
    "合约号,类型,名义金额,币种,起始日,到期日,对手方,信用评级,描述\n"
    "FX-CHK-1,远期,100000,USD,2027-01-01,2027-06-30,中国银行,AA+,远期结汇\n"
)
VALUATION = (
    "关系编号,估值日,工具公允价值变动,被套期项目现值变动,即期要素,估值来源\n"
    "H-2026-031,2026-12-31,31000,-30000,30000,中国银行估值\n"
)
GL = "期间,科目编码,科目名称,期初余额,本期借方,本期贷方,期末余额\n2026-12,1101,衍生工具,0,1000,0,1000\n"


class CheckDataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "haa.db")
        conn = db.init(self.db_path)
        conn.close()

    def tearDown(self):
        import shutil

        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def test_all_valid(self):
        files = {
            "exposures": self._write("e.csv", EXPOSURE),
            "instruments": self._write("i.csv", INSTRUMENT),
            "valuations": self._write("v.csv", VALUATION),
            "gl": self._write("g.csv", GL),
        }
        report = check_data.run(files, self.db_path)
        self.assertTrue(report["ok"])
        self.assertEqual(len(report["results"]), 4)

    def test_unknown_entity_fails(self):
        bad = EXPOSURE.replace("华东制造有限公司", "不存在的公司")
        report = check_data.run({"exposures": self._write("e.csv", bad)}, self.db_path)
        self.assertFalse(report["ok"])
        self.assertIn("主体不存在", report["results"][0]["error"])

    def test_unknown_relation_fails(self):
        bad = VALUATION.replace("H-2026-031", "H-9999-999")
        report = check_data.run({"valuations": self._write("v.csv", bad)}, self.db_path)
        self.assertFalse(report["ok"])
        self.assertIn("关系不存在", report["results"][0]["error"])

    def test_no_files(self):
        with self.assertRaises(ValueError):
            check_data.run({}, self.db_path)


if __name__ == "__main__":
    unittest.main()
